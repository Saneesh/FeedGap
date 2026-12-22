"""The swarm's runner: cells on a pool of threads, with the main thread as the scheduler.

Worker threads only run shoppers. The main thread submits cells, and saves each finished run, so the
SQLite store never sees two writers at once. All runs share one gateway, so its rate limit and
cache cover the whole batch.

Threads suit this work: a run spends almost all its time waiting for the model's reply over the
network, and Python releases its global lock while a thread waits, so the others go on meanwhile.
"""

from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from decimal import Decimal

from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.runs.store import BatchRecord, BatchStatus, RunStore
from feedgap.shop.agent import RunRecord
from feedgap.swarm.plan import Cell

# Makes one cell's run; called on a worker thread.
RunCell = Callable[[Cell], RunRecord]


@dataclass(frozen=True)
class BatchResult:
    """How a batch ended, the runs it saved in this call, and the batch's whole cost."""

    status: BatchStatus
    runs: tuple[RunRecord, ...]
    cost: Decimal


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
    """
    pending = list(cells)
    running: dict[Future[RunRecord], Cell] = {}
    saved: list[RunRecord] = []
    cost = batch.cost
    status = BatchStatus.DONE
    # `with` waits for every thread to finish before the block ends, whatever happens inside.
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="swarm") as pool:
        while pending or running:
            while (
                pending
                and len(running) < workers
                and _fits(cost, len(running), run_cap=run_cap, batch_cap=batch_cap)
            ):
                cell = pending.pop(0)
                running[pool.submit(run_cell, cell)] = cell
            if not running:
                # Cells are left, but not even one fits with nothing else running.
                status = BatchStatus.BUDGET
                break
            # Wait until at least one running cell finishes; `done` is the set that has.
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                cell = running.pop(future)
                record = future.result()
                store.save(record)
                saved.append(record)
                cost += _run_cost(record)
                store.update_batch(batch.batch_id, BatchStatus.RUNNING, cost)
                progress(_progress_line(len(saved), len(cells), cell, record))
    store.update_batch(batch.batch_id, status, cost)
    return BatchResult(status=status, runs=tuple(saved), cost=cost)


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
