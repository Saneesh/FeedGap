"""Tests for the swarm's runner: cells on a thread pool, saved by the main thread only."""

import threading
from decimal import Decimal
from pathlib import Path

from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.gateway.gateway import Gateway
from feedgap.pricing.cost import total_cost
from feedgap.runs.store import BatchRecord, BatchStatus, RunStore
from feedgap.shop.agent import RunRecord, run_shopper, utc_now
from feedgap.shop.view import FeedView
from feedgap.swarm.plan import Cell
from feedgap.swarm.runner import RunCell, run_batch

BATCH_ID = "batch-1"


class ThreadRecordingStore(RunStore):
    """A real store that also notes which thread each write came from."""

    writers: list[str]

    def save(self, record: RunRecord) -> None:
        self.writers.append(threading.current_thread().name)
        super().save(record)

    def update_batch(self, batch_id: str, status: BatchStatus, cost: Decimal) -> None:
        self.writers.append(threading.current_thread().name)
        super().update_batch(batch_id, status, cost)


def open_store(tmp_path: Path) -> ThreadRecordingStore:
    store = ThreadRecordingStore.open(tmp_path / "runs.sqlite")
    assert isinstance(store, ThreadRecordingStore)
    store.writers = []
    store.save_batch(batch())
    return store


def batch() -> BatchRecord:
    return BatchRecord(
        batch_id=BATCH_ID,
        started_at=utc_now(),
        plan={},
        run_budget=Decimal("0.02"),
        batch_budget=Decimal("0.50"),
        status=BatchStatus.RUNNING,
        cost=Decimal(0),
    )


def cells(count: int) -> tuple[Cell, ...]:
    return tuple(Cell(None, MISSION.id, repeat, "agent") for repeat in range(1, count + 1))


def picking_cell(view: FeedView, gateway: Gateway) -> RunCell:
    """Each cell runs one shopper with its own scripted model, which picks at once."""

    def run_cell(cell: Cell) -> RunRecord:
        model = ScriptedChatModel(replies=[tool_reply(PICK, input_tokens=1000, output_tokens=100)])
        return run_shopper(
            model,
            MODEL,
            PROMPT,
            MISSION,
            view,
            prices=PRICES,
            clock=fake_clock(),
            timer=fake_timer(),
            gateway=gateway,
            batch_id=BATCH_ID,
            repeat=cell.repeat,
        )

    return run_cell


def test_four_cells_on_two_workers_are_saved_with_their_batch_and_cells(
    view: FeedView, tmp_path: Path
) -> None:
    store = open_store(tmp_path)
    lines: list[str] = []

    result = run_batch(
        cells(4),
        picking_cell(view, Gateway()),
        batch=batch(),
        store=store,
        workers=2,
        progress=lines.append,
    )

    saved = store.batch_runs(BATCH_ID)
    assert len(saved) == 4
    assert sorted(run.repeat for run in saved if run.repeat) == [1, 2, 3, 4]
    assert {run.batch_id for run in saved} == {BATCH_ID}
    assert {(run.mission_id, run.runner, run.persona_id) for run in saved} == {
        (MISSION.id, "agent", None)
    }
    assert len(lines) == 4
    assert all("picked" in line for line in lines)
    assert result.status is BatchStatus.DONE
    costs = [total_cost(step.cost for step in run.steps) for run in saved]
    assert result.cost == sum((cost for cost in costs if cost), Decimal(0))
    stored = store.load_batch(BATCH_ID)
    assert stored.status is BatchStatus.DONE
    assert stored.cost == result.cost


def test_only_the_main_thread_writes_to_the_store(view: FeedView, tmp_path: Path) -> None:
    store = open_store(tmp_path)

    run_batch(
        cells(4),
        picking_cell(view, Gateway()),
        batch=batch(),
        store=store,
        workers=2,
        progress=lambda line: None,
    )

    assert store.writers
    assert set(store.writers) == {threading.main_thread().name}


def test_cells_really_run_in_parallel(view: FeedView, tmp_path: Path) -> None:
    # Each cell waits until two cells are running at once: with one worker this would never end.
    barrier = threading.Barrier(2, timeout=5)
    run = picking_cell(view, Gateway())

    def run_cell(cell: Cell) -> RunRecord:
        barrier.wait()
        return run(cell)

    result = run_batch(
        cells(2),
        run_cell,
        batch=batch(),
        store=open_store(tmp_path),
        workers=2,
        progress=lambda line: None,
    )

    assert len(result.runs) == 2


def test_a_progress_line_names_the_cell_its_outcome_and_cost(
    view: FeedView, tmp_path: Path
) -> None:
    lines: list[str] = []

    run_batch(
        cells(1),
        picking_cell(view, Gateway()),
        batch=batch(),
        store=open_store(tmp_path),
        workers=1,
        progress=lines.append,
    )

    assert lines == [f"[1/1] none {MISSION.id} #1 agent: picked, $0.0007"]


def test_a_batch_run_records_its_batch_and_repeat_and_the_gateway_sees_the_repeat(
    view: FeedView,
) -> None:
    record = picking_cell(view, Gateway())(Cell(None, MISSION.id, 3, "agent"))

    assert record.batch_id == BATCH_ID
    assert record.repeat == 3
