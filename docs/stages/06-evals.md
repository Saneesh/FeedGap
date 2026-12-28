# Stage 6: Evals

Git tag: `stage-06`. OpenSpec change: `stage-06-evals`.

> **Draft.** The sweep (batch `d14055fb`) is still running on the free tier. Sections marked
> _TODO (sweep)_ are filled in when it ends and a setup is chosen.

## What this stage adds

- **A clean feed:** `feedgap data generate --clean` writes the same synthetic catalog with no
  planted problems, so every miss is the shopper's fault, not the feed's.
- **Scores:** a pass rate with its 95% Wilson interval, cost per completed mission, median calls
  and latency, overall and per persona.
- **A quality bar:** `src/feedgap/evals/data/quality_bar.json` (`bar/v1`), written by the human
  after the baseline.
- **Reasoning effort as a setting:** `FEEDGAP_REASONING_EFFORT` and `shop --effort`, checked against
  `src/feedgap/models/data/capabilities.json`, and recorded on every run (run store version 3).
- **The sweep:** `feedgap evals sweep` runs a grid of setups (runner × effort × max steps) as one
  swarm batch, cheapest first, and skips a setup once it can no longer clear the bar.
- **The report and the choice:** `feedgap evals report` recommends the cheapest setup that clears
  the bar; `feedgap evals choose` records the human's choice in `chosen_setup.json`.
- **Recordings, replay and the gate:** `feedgap evals record` copies the chosen setup's replies from
  the response cache into `recordings.jsonl`. `feedgap evals gate` replays them in CI, with no key,
  and fails if the pass rate drops below the bar or the cost rises past the chosen setup's.
- **One retry for an unparsable reply:** the gateway now retries Groq's HTTP 400
  `output_parse_failed` once.

## Why the problem needs each piece

FeedGap's later stages measure how a feed change moves the shopper's results (Run A against Run B).
That only means something if the shopper itself is good enough, and no more expensive than it needs
to be. The project's goal is the lowest cost that meets the "right" quality bar.

- **A clean feed:** on the planted feed, a lost sale can be the feed's fault, which is what FeedGap
  exists to find. To judge the shopper, the feed must hide nothing.
- **A bar:** "good enough" is a product decision. Writing it in a versioned file makes it a
  reviewed decision, not a number buried in code.
- **A sweep:** effort and step limit change cost for a fixed model. The only way to know which
  setting is cheapest at the bar is to measure each one.
- **A gate:** once a setup is chosen, any later code change could quietly drop it below the bar or
  raise its cost. The gate checks on every push.

## The flow

```mermaid
flowchart LR
    CLEAN[feedgap data generate --clean] --> BASE[baseline<br/>evals sweep: agent/default/8]
    BASE --> BAR[human writes<br/>quality_bar.json bar/v1]
    BAR --> SWEEP[evals sweep<br/>9 setups, cheapest first,<br/>eliminate hopeless ones]
    SWEEP --> REPORT[evals report<br/>cheapest setup clearing the bar]
    REPORT --> CHOOSE[evals choose<br/>chosen_setup.json]
    CHOOSE --> RECORD[evals record<br/>recordings.jsonl from the cache]
    RECORD --> GATE[CI: evals gate<br/>replay, judge, compare]
```

## How the scores work

**A setup** is named `runner/effort/max-steps`, such as `agent/low/4` or `workflow/high/3`. The
baseline, today's defaults, is `agent/default/8`. Each setup runs the same eval set: 3 personas × 6
core missions × 1 repeat, 18 runs.

**A pass** is the right outcome for the customer: `right_pick`, or `right_no_pick` when nothing fits.
`wrong_pick`, `missed` and `not_judged` (a run that ended in `error`) all fail. Counting errors as
failures stops a setup that fails loudly from looking better than one that tries and misses.

**The Wilson interval** answers "how sure are we of this pass rate?". With `p` passes out of `n` runs
and `z = 1.96` for 95%:

```
centre = (p/n + z²/2n) / (1 + z²/n)
spread = z × sqrt(p/n × (1 − p/n) / n + z²/4n²) / (1 + z²/n)
range  = centre ± spread
```

Unlike the simple `p/n ± z × sqrt(...)` formula, it never goes below 0 or above 1, and it stays
sensible at 17 of 18 or 18 of 18. The report prints it next to every pass rate, but **the point
estimate decides**: reaching 0.9 on the lower bound would take 35 or more runs per setup, days of
free quota each.

**Cost per completed mission** is a setup's total cost divided by its passing runs. A setup that is
cheap per call but needs more calls, or fails more often, is not cheaper for the merchant. Cached
calls count at the cost they had when first made, so a resumed batch doesn't look cheaper.

**Elimination:** with a bar `b` and `n` cells, a setup may fail at most `floor((1 − b) × n)` runs. At
`bar/v1` (0.9) and 18 cells that is `floor(1.8) = 1`. At its second failure the setup can't clear the
bar, so its unrun cells are skipped and the report marks it `eliminated`. Setups run cheapest first,
so the ones most likely to be chosen are measured first, and resume recomputes elimination from the
saved runs.

**A setup's status** in the report is one of `cleared`, `below the bar`, `eliminated`, `unfinished`
(not every cell has run), `no runs`, or `not checked` (no bar yet). Only a `cleared` setup with a
known cost can be recommended or chosen.

## Results

### The baseline

Batch `10ddd7c6`, 27 Dec, `agent/default/8` on `groq:openai/gpt-oss-20b`, caps of $0.02 a run and
$0.50 a batch. It finished in one sitting, 84 requests.

| Setup | Runs | Pass rate (95% range) | Per completed | Calls | Latency p50/p95 |
|---|---|---|---|---|---|
| `agent/default/8` | 18 | 0.94 (0.74 to 0.99) | $0.00122 | 5 | 451 s / 1625 s |

| Persona | Pass rate |
|---|---|
| `careful/v1` | 0.83 (5/6) |
| `hurried/v1` | 1.00 (6/6) |
| `text_first/v1` | 1.00 (6/6) |

The batch cost $0.0207. 41.5% of input tokens came from Groq's prompt cache. The latency is almost
all rate-limit waiting on the free tier's 8,000 tokens a minute, not model time, so it sets no
latency bar.

**The one failure** was the same as stage 5's: on the fifth call of `careful/v1` ×
`family-dishwasher`, Groq refused the reply with HTTP 400 `output_parse_failed`, because
`gpt-oss-20b` wrote a tool call it couldn't parse. The run had already found and read the two
fitting dishwashers. Since the model writes something different on each try, the gateway now retries
this error once (decision "One retry for a reply the provider couldn't parse"). The baseline was not
rerun, so its failure stays in the record.

**The bar:** the human set `bar/v1` at a pass rate of 0.9 on 28 Dec. It allows 1 failure in 18, and
the baseline clears it.

### The sweep

_TODO (sweep): batch `d14055fb`, 162 cells over 9 setups. Fill in:_

- _sittings, days and requests used, and how each sitting ended;_
- _a table per setup: runs, pass rate (95% range), per completed, calls, latency, status;_
- _eliminated setups and after how many runs;_
- _per persona for each setup;_
- _what effort changed (low, medium, high) and what max steps changed (4 against 8), and whether
  the workflow needs a loop at all._

The sweep has no baseline setup in it: every setup in the grid sets an effort. The baseline's batch
above stands beside it.

### The chosen setup

_TODO (sweep): the setup the human chose, its scores, its cost against the baseline's $0.00122, and
why._

## What the gate catches, and what it can't

`feedgap evals gate` rebuilds the clean catalog in memory, replays the chosen setup's 18 runs from
`recordings.jsonl` through the gateway's replay mode, judges them and scores them. It fails on:

- **a call with no recording:** FeedGap changed what the model reads (a prompt, a tool schema, a
  tool's output), so the recordings are out of date. That is the point where CLAUDE.md asks for an
  eval run;
- **a pass rate below the bar;**
- **a cost per completed mission above the chosen cost plus its tolerance** (10% by default), for
  example after a price file change.

In GitHub Actions each failure is also an `::error::` annotation. With no chosen setup the gate
passes and says there is nothing to check.

**It catches** changes to FeedGap's own code that turn the same model replies into a different
result: the pick rule, the judge, the truth, the prices. **It can't catch** the model answering
differently today. Replay is keyed by the cache key, a hash over everything the model reads, so a
replayed run is exactly the recorded run. Model drift needs a scheduled live eval, which is left
out.

### How this maps to a production pipeline

| FeedGap now | Production stand-in |
|---|---|
| Clean feed and eval set | A golden dataset of tasks with known answers |
| `quality_bar.json` | A quality SLO, reviewed like code |
| `evals sweep` with elimination | A config sweep with early stopping on an experiment platform |
| Cost per completed mission | Unit economics per successful task |
| `chosen_setup.json` | A pinned model and parameter config, deployed by review |
| Recordings and replay | A regression suite over recorded traces |
| `evals gate` in CI | A deploy gate on quality and cost |
| Not here | Scheduled live evals and online monitoring for model drift |

## Try it

These need no chat model:

```bash
git checkout stage-06
uv sync
uv run feedgap data generate --clean
uv run feedgap evals sweep --dry-run
uv run feedgap evals sweep --runners agent --efforts default --max-steps 8 --dry-run
uv run feedgap evals gate
uv run pytest tests/evals tests/shop/test_evals_report.py tests/shop/test_evals_gate.py -v
```

`feedgap evals report --batch <batch-id>` also calls no model, but needs a batch in your own run
store.

These call the persona model. Each one shows its model and caps first:

```bash
uv run feedgap shop slim-quiet-dishwasher --effort low
uv run feedgap evals sweep --runners agent --efforts default --max-steps 8   # the baseline, ~85 requests
uv run feedgap evals sweep                                                   # the grid, ~576 requests
uv run feedgap swarm resume <batch-id> --feed data/generated/clean/feed.jsonl \
    --answer-key data/generated/clean/answer_key.json                        # after a daily limit
```

Then, with no model call:

```bash
uv run feedgap evals report --batch <batch-id>
uv run feedgap evals choose --batch <batch-id> --setup <setup>
uv run feedgap evals record          # from the response cache; --allow-live is a paid run
uv run feedgap evals gate
```

## Left out on purpose

- **Sweeping models:** stage 9 compares models. This stage fixes the model and prompt and tunes the
  two levers that change cost for them.
- **Two or more repeats per cell:** they would double a sweep that already takes about six days on
  the free tier.
- **The baseline in the sweep's grid:** adding the default effort would put `agent/default/8` in the
  same batch, for about one more day. The baseline's own batch stands beside it instead.
- **Deciding on the interval's lower bound:** statistically safer, but not affordable at 18 runs.
- **An eval platform** (Braintrust, LangSmith datasets, promptfoo): a service or a dependency, and
  the gate must run in CI with no key.
- **HTTP cassettes** (`vcrpy`): a new dependency, and they hold request headers, where the key lives.
- **A live eval in CI or on a schedule:** it needs a key in CI and spends quota on every push.

## Exercise

Add max steps 6 to the grid and resume. In a run with no daily limit left, start from the dry run:

```bash
uv run feedgap evals sweep --runners agent --efforts low,medium,high --max-steps 4,6,8 --dry-run
```

It lists 9 agent setups instead of 6. Run it live (it shows its caps first), resume it across days,
and compare the new `agent/*/6` rows with 4 and 8 in `feedgap evals report`. The response cache makes
the 4- and 8-step cells free. Is there a step limit below 8 that still clears `bar/v1` for less per
completed mission?
