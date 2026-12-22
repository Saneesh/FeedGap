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
) -> BatchResult:
    """Run `cells` on `workers` threads, saving each run to `store` as it finishes.

    `batch` must already be in the store; its cost so far (from an earlier, stopped call) counts
    towards the batch's cost. `progress` is given one line per finished run.
    """
    pending = list(cells)
    running: dict[Future[RunRecord], Cell] = {}
    saved: list[RunRecord] = []
    cost = batch.cost
    # `with` waits for every thread to finish before the block ends, whatever happens inside.
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="swarm") as pool:
        while pending or running:
            while pending and len(running) < workers:
                cell = pending.pop(0)
                running[pool.submit(run_cell, cell)] = cell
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
    store.update_batch(batch.batch_id, BatchStatus.DONE, cost)
    return BatchResult(status=BatchStatus.DONE, runs=tuple(saved), cost=cost)


def _run_cost(record: RunRecord) -> Decimal:
    """What a run cost; 0 when its cost is unknown (an unpriced model)."""
    return total_cost(step.cost for step in record.steps) or Decimal(0)


def _progress_line(number: int, total: int, cell: Cell, record: RunRecord) -> str:
    """One finished run: `[3/18] careful/v1 slim-quiet-dishwasher #1 agent: picked, $0.0012`."""
    run_cost = total_cost(step.cost for step in record.steps)
    cost_text = f"${decimal_text(run_cost)}" if run_cost is not None else "cost unknown"
    return f"[{number}/{total}] {cell.label()}: {record.outcome.value}, {cost_text}"
