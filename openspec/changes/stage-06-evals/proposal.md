# Proposal

Learning-path stage: **stage 6, Evals I** (docs/ROADMAP.md). Git tag `stage-06` when done.

## Why

FeedGap's goal is the lowest cost that still meets the right level of quality, and no more. That
needs three things stage 5 doesn't have:

- **A quality bar:** a measured, written-down standard for what a good shopper run is.
- **The cheapest setup that clears the bar:** found by measuring each setup, not by guessing.
- **A check that keeps it there:** so a later change that lowers quality or raises cost fails in CI
  instead of slipping through.

The shopper must be judged on a **clean feed**, with no planted problems, so that a failure there is
the shopper's and not the feed's. Every later stage (Fixer, Critic, Run B) relies on the shopper
being good enough, at a known cost.

## What Changes

- **A clean feed:** `feedgap data generate --clean` writes a feed with no planted problems and an
  empty answer key, from the generator that already exists (`generate_clean_catalog`). The eval set
  is persona × core mission on this feed. The eval refuses a mission with no relevant product on the
  clean feed.
- **Reasoning effort as a setting:** `FEEDGAP_REASONING_EFFORT` (`low`, `medium` or `high`, unset by
  default, which means the provider's own default) and `feedgap shop --effort`.
  - **Which models accept it:** only those listed in a small model-capabilities file. A model
    without the capability is refused before any call.
  - **What records it:** the effort goes into the cache key, the run record and the spans.
- **Scoring a setup:** a **setup** is runner × reasoning effort × max steps, with the prompt and the
  model. For each setup, the scores are:
  - **pass rate:** a run passes when the customer got the right outcome (`right_pick`, or
    `right_no_pick` when nothing fits). The rate is shown with a 95% Wilson interval.
  - **cost per completed mission:** the setup's total cost divided by its passing runs.
  - **per persona:** both scores, and the calls and latency per run.
- **A baseline and a quality bar:** the baseline is today's default setup (agent, effort unset, 8
  steps), measured on the clean feed. The bar is a versioned file
  (`src/feedgap/evals/data/quality_bar.json`, ID `bar/v1`). It holds a minimum pass rate and its
  reason, and the human sets it after seeing the baseline.
- **The sweep:** `feedgap evals sweep` runs a swarm batch over a grid on the clean feed.
  - **The grid:** runner × effort × max steps. The default is the agent with efforts low, medium
    and high and 4 or 8 steps, plus the workflow with efforts low, medium and high: 9 setups.
  - **Elimination:** a setup stops early once it can no longer clear the bar, so failing setups
    don't use up the daily quota. Setups run cheapest-estimated first.
  - **Dry run:** it estimates requests and days on the free tier.
  - **Resume:** `feedgap swarm resume` resumes it, as any batch.
- **Choosing the setup:** `feedgap evals report --batch ID` prints every setup's scores and
  recommends the cheapest setup that clears the bar. `feedgap evals choose --batch ID --setup ID`
  writes the choice and its measured cost to `src/feedgap/evals/data/chosen_setup.json`.
- **Recorded responses:** `feedgap evals record` writes the chosen setup's model replies to
  `src/feedgap/evals/data/recordings.jsonl`. It takes them from the response cache, so recording
  makes no live call unless `--allow-live` is given.
- **A CI gate:** `feedgap evals gate` replays the chosen setup's eval set from the recordings, with
  no network and no API key, and fails when any of these happens:
  - the pass rate falls below the bar;
  - the cost per completed mission rises above the chosen setup's by more than its tolerance
    (default 10%);
  - a call has no recording, because a prompt, tool or message changed and the recordings need
    re-recording.

  Each failure is printed as a GitHub Actions error annotation. CI gains the step.
- **Run store version 3:** the reasoning effort and the max steps on each run. A version 2 file is
  upgraded in place with a backup. `feedgap runs` gains `--by effort` and `--by max_steps`.

## Capabilities

### New Capabilities
- `shopper-evals`: the clean-feed eval set, setups and their scores, the quality bar file, the
  baseline, the sweep with elimination, the evals report and choosing the setup.
- `eval-gate`: recorded responses (record and replay) and the CI gate with its alerts.

### Modified Capabilities
- `synthetic-catalog`: `feedgap data generate --clean`.
- `configuration`: the `FEEDGAP_REASONING_EFFORT` setting, and the free tier's daily request limit
  (`FEEDGAP_RATE_RPD`, used for estimates only).
- `model-clients`: reasoning effort passed to the model, checked against the model-capabilities file.
- `model-gateway`: the reasoning effort in the cache key; a replay mode that never calls a model.
- `swarm`: reasoning effort and max steps as plan dimensions, a request and day estimate in the dry
  run, elimination against the bar, and old batch plans read with today's defaults.
- `shopper-agent`: `feedgap shop --effort`; the effort and max steps in the run record.
- `shopper-workflow`: the effort applies to both model calls and is recorded.
- `run-store`: format version 3, with an in-place upgrade from version 2.
- `run-report`: grouping and filters by effort and max steps.

## Impact

- **New code:** a package `src/feedgap/evals/` (`setups`, `scores`, `bar`, `sweep`, `recording`,
  `gate`, `report`), and data files under `src/feedgap/evals/data/`. There is also
  `src/feedgap/models/data/capabilities.json`.
- **Changed:** the model client, the gateway (cache key, replay), the swarm plan and scheduler, the
  run record, store and report, the CLI (`data generate --clean`, `shop --effort`, `evals sweep |
  report | choose | record | gate`), `.env.example`, and `.github/workflows/ci.yml`.
- **No new dependency:** the Wilson interval is a formula, and recordings are JSON Lines.
- **Live use on Groq's free tier,** where the binding limit is 100 requests a day:
  - **The baseline:** 18 agent runs, about 85 requests, about one day.
  - **The default sweep:** 9 setups × 18 runs, about 540 requests before elimination, so 3 to 6
    days with resume. On Groq's paid Developer plan it would take minutes, for about $0.15.
  - **Approval:** every live run needs the human's approval, with the model and caps stated.
  - **The order:** live runs start only after stage 5's batch has finished, since both share the
    quota.
- Stage 5 must be archived before this change is archived, because this change's deltas build on
  stage 5's `swarm`, `model-gateway` and `run-store` requirements.

## Out of scope

- **A scheduled live eval against the provider**, which would catch model drift. The gate replays
  recordings, so it catches changes in FeedGap's code, prompts and prices, not in the model. The
  production mapping names the scheduled eval.
- **Confidence intervals for decisions and a control group:** stage 12. Here the interval is shown
  but the bar uses the point estimate.
- **Sweeping models or providers:** model comparison is stage 9, and model per role is stage 8.
- **Sweeping prompts or personas:** prompts stay `shopper/v2` and `workflow/v1`.
- **Evals of the Fixer and the Critic:** stage 9.
- **Making the chosen setup the default for `shop` and `swarm`:** the human sets it in `.env`.
- **Fixing the rate limiter's high token estimate,** a stage 5 follow-up. The daily request limit,
  not the per-minute estimate, decides how long a sweep takes.
