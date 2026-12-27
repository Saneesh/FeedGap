"""The swarm's runner: cells on a pool of threads, with the main thread as the scheduler.

Worker threads only run shoppers. The main thread submits cells, and saves each finished run, so the
SQLite store never sees two writers at once. All runs share one gateway, so its rate limit and
cache cover the whole batch.

Threads suit this work: a run spends almost all its time waiting for the model's reply over the
network, and Python releases its global lock while a thread waits, so the others go on meanwhile.
"""

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from feedgap.gateway.retry import RateLimited
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.runs.store import BatchRecord, BatchStatus, RunStore
from feedgap.shop.agent import RunRecord
from feedgap.swarm.plan import Cell
from feedgap.telemetry.logs import log_event

# Makes one cell's run; called on a worker thread.
RunCell = Callable[[Cell], RunRecord]


class CellGate(Protocol):
    """Decides, before a cell starts, whether it is skipped. The scheduler gives it each finished
    run, on the main thread, and goes on with the gate `after` returns; a gate never changes.

    A `Protocol` names the methods a gate must have without a base class to inherit: the sweep's
    elimination is one, and a test can pass any small class with the same two methods.
    """

    def skips(self, cell: Cell) -> bool: ...

    def after(self, cell: Cell, record: RunRecord) -> "CellGate": ...


@dataclass(frozen=True)
class BatchResult:
    """How a batch ended, the runs it saved in this call, and the batch's whole cost.

    `retry_after_seconds` is the wait the provider asked for, when a rate limit stopped the batch.
    `skipped` are the cells the gate skipped.
    """

    status: BatchStatus
    runs: tuple[RunRecord, ...]
    cost: Decimal
    retry_after_seconds: float | None = None
    skipped: tuple[Cell, ...] = ()


def run_batch(
    cells: Sequence[Cell],
    run_cell: RunCell,
    *,
    batch: BatchRecord,
    store: RunStore,
    workers: int,
    progress: Callable[[str], None],
    run_cap: Decimal | None = None,
    batch_cap: Decimal | None = None,
    gate: CellGate | None = None,
) -> BatchResult:
    """Run `cells` on `workers` threads, saving each run to `store` as it finishes.

    `batch` must already be in the store; its cost so far (from an earlier, stopped call) counts
    towards the batch's cost. `progress` is given one line per finished run.

    With both caps, a cell starts only while the batch's cost, plus one `run_cap` reserved for
    each running cell, plus this cell's `run_cap`, stays within `batch_cap`. A run can't cost
    more than its cap (the gateway sees to that), so the batch can't pass its cap even with every
    worker busy. When a cell can't start, the scheduler waits for a running cell to finish and
    checks again; with no cell running, the batch ends `budget`. Without caps (an unpriced model
    run with `--allow-unpriced`) every cell runs.

    Two things stop the batch early. A run raising `RateLimited` (the provider asks for a longer
    wait than the gateway makes, as at a daily limit) ends it `rate_limited`; an interrupt
    (Ctrl-C) ends it `stopped`. Either way no new cell starts, the running cells finish and are
    saved, and the cell that failed is not saved, so `feedgap swarm resume` runs it again.

    With a `gate`, a cell it skips when its turn comes isn't run or saved. Cells already running
    when the gate closes on their setup finish and are saved. A batch with skipped cells still ends
    `done`: the skips were decided, not left unfinished.
    """
    pending = list(cells)
    running: dict[Future[RunRecord], Cell] = {}
    saved: list[RunRecord] = []
    skipped: list[Cell] = []
    cost = batch.cost
    status = BatchStatus.DONE
    retry_after: float | None = None
    _log(
        "batch_started",
        batch,
        cells=len(cells),
        run_cap=_text(run_cap),
        batch_cap=_text(batch_cap),
    )
    # `with` waits for every thread to finish before the block ends, whatever happens inside.
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="swarm") as pool:
        while pending or running:
            while (
                status is BatchStatus.DONE
                and pending
                and len(running) < workers
                and _fits(cost, len(running), run_cap=run_cap, batch_cap=batch_cap)
            ):
                cell = pending.pop(0)
                if gate is not None and gate.skips(cell):
                    skipped.append(cell)
                    _log("cell_skipped", batch, cell=cell.label())
                    continue
                running[pool.submit(run_cell, cell)] = cell
            if not running:
                if status is BatchStatus.DONE and pending:
                    # Cells are left, but not even one fits with nothing else running.
                    status = BatchStatus.BUDGET
                break
            try:
                # Wait until at least one running cell finishes; `done` is the set that has.
                done, _ = wait(running, return_when=FIRST_COMPLETED)
            except KeyboardInterrupt:
                # Ctrl-C reaches the main thread here. Stop starting cells; the loop goes on
                # waiting for the running ones.
                status = BatchStatus.STOPPED
                continue
            for future in done:
                cell = running.pop(future)
                try:
                    record = future.result()
                # `future.result()` raises what the cell raised. The cell isn't saved.
                except RateLimited as error:
                    status = BatchStatus.RATE_LIMITED
                    retry_after = error.retry_after_seconds
                    continue
                except KeyboardInterrupt:
                    status = BatchStatus.STOPPED
                    continue
                store.save(record)
                saved.append(record)
                if gate is not None:
                    gate = gate.after(cell, record)
                cost += _run_cost(record)
                store.update_batch(batch.batch_id, BatchStatus.RUNNING, cost)
                run_cost = total_cost(step.cost for step in record.steps)
                _log(
                    "cell_finished",
                    batch,
                    cell=cell.label(),
                    run=record.run_id,
                    outcome=record.outcome.value,
                    cost=_text(run_cost),
                )
                progress(_progress_line(len(saved), len(cells), cell, record))
    store.update_batch(batch.batch_id, status, cost)
    _log(
        "batch_finished",
        batch,
        status=status.value,
        runs_saved=len(saved),
        cells_skipped=len(skipped),
        cost=_text(cost),
    )
    return BatchResult(
        status=status,
        runs=tuple(saved),
        cost=cost,
        retry_after_seconds=retry_after,
        skipped=tuple(skipped),
    )


def _log(event: str, batch: BatchRecord, *, run: str | None = None, **fields: object) -> None:
    """One batch event in the run log. A `cell_finished` line carries its run's ID."""
    log_event(logging.INFO, event, run_id=run, trace_id=None, batch_id=batch.batch_id, **fields)


def _text(value: Decimal | None) -> str | None:
    return decimal_text(value) if value is not None else None


def _fits(
    cost: Decimal, running: int, *, run_cap: Decimal | None, batch_cap: Decimal | None
) -> bool:
    """Whether one more cell can start without the batch being able to pass its cap."""
    if run_cap is None or batch_cap is None:
        return True
    return cost + run_cap * running + run_cap <= batch_cap


def _run_cost(record: RunRecord) -> Decimal:
    """What a run cost; 0 when its cost is unknown (an unpriced model)."""
    return total_cost(step.cost for step in record.steps) or Decimal(0)


def _progress_line(number: int, total: int, cell: Cell, record: RunRecord) -> str:
    """One finished run: `[3/18] careful/v1 slim-quiet-dishwasher #1 agent: picked, $0.0012`."""
    run_cost = total_cost(step.cost for step in record.steps)
    cost_text = f"${decimal_text(run_cost)}" if run_cost is not None else "cost unknown"
    return f"[{number}/{total}] {cell.label()}: {record.outcome.value}, {cost_text}"
