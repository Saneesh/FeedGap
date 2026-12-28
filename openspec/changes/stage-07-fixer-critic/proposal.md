# Proposal

Learning-path stage: **stage 7, Fixer and Critic** (docs/ROADMAP.md). Git tag `stage-07` when done.

## Why

The gap scan finds which required fields a shopper can't rely on, but it can't fill them. A value
hidden in a product's text, such as a width written only as `W600×D650mm` in the description, is the
fix the merchant needs. A model can find it, and a model can also invent it. A proposal the merchant
approves must therefore come with **evidence**: a verbatim quote from the listing, checked by code
and by an independent Critic, so a guess never reaches the catalog.

This is the Fix step of the pipeline (roadmap step 5). Stage 8 adds images and stage 9 measures the
Fixer and the Critic, and both build on the loop this stage defines.

## What Changes

- **Fix jobs from the gap scan:** `feedgap fix <feed>` turns each `missing`, `invalid_unit` or
  `implausible` gap into one job (product, field). No shopper runs are needed. Conflicts are not jobs: the listing states
  two values and only the merchant can say which is right.
- **The Fixer:** one structured model call per job. It reads the product's title, bullet points and
  description, and answers with either a claim (value, unit, the source and a verbatim quote) or
  "not found". Its prompt is a versioned file (`fixer/v1`).
- **The evidence check (code only):** a claim passes only when all of these hold:
  - the quote appears in the named source;
  - the quote contains the claimed number;
  - the unit is of the field's kind, and the value is inside the pack's plausible range;
  - the quote doesn't label that number as a different field.
- **The Critic:** a separate structured call with its own prompt (`critic/v1`). It sees the field,
  the claim, the quote and the product text, never the Fixer's reasoning, and answers accept or
  reject with a reason.
- **The Fixer–Critic loop:** a LangGraph `StateGraph`: Fixer → evidence check → Critic. When the check
  fails or the Critic rejects, the Fixer gets one more round with the reason. Each job ends as one of
  `proposed`, `not_found`, `rejected` or `error`.
- **Proposals file:** each finished job is written as one line of JSON Lines. A line holds the job,
  its outcome, the proposed value with its evidence, and a trail of every round. Each round records
  the role, prompt ID, model, tokens, cost, latency and verdict. An interrupted run resumes by
  skipping the jobs already in the file. Stage 11's approval screen reads this file.
- **Cost and limits:** every call goes through the stage 5 gateway: cache, rate limit, retries, and
  the budget caps per job and per run. `--dry-run` lists the jobs and estimates calls and cost
  without calling a model.
- **Models per role:** the Fixer uses the `fixer` role's model and the Critic the `critic` role's,
  both falling back to the default model.
- **A check against the answer key:** with `--answer-key`, the summary counts proposals that are
  right and wrong, values that were missed, and correct "not found" answers.
  - **The trap:** on today's catalog, text holds the answer only for `missing_text` problems. Every
    proposal for any other problem is a hallucination that got through.

## Capabilities

### New Capabilities
- `fixer`: fix jobs from the gap scan, the Fixer's call and its structured claim or "not found".
- `evidence-check`: the code-only check of a claim against the listing and the category pack.
- `critic`: the Critic's call, what it is shown and its verdict.
- `fix-loop`: the Fixer–Critic graph, rounds and outcomes, the proposals file with resume, the
  `feedgap fix` command with its dry run, and the answer-key comparison.

### Modified Capabilities
- `model-gateway`: the Fixer and the Critic call through the gateway, and the call context's runner
  can be `fixer` or `critic`.
- `tracing`: one trace per fix job, with a span per Fixer and Critic call.

## Impact

- **New code:**
  - a package `src/feedgap/fix/` (`jobs`, `fixer`, `evidence`, `critic`, `loop`, `proposals`,
    `report`);
  - prompts `src/feedgap/prompts/fixer/v1.md` and `src/feedgap/prompts/critic/v1.md`;
  - the `feedgap fix` command.
- **Reused:** the gap scan, the text-value parser (`scan/text_values.py`), category packs, unit
  conversion, the gateway, telemetry and the prompt loader. Shopper, workflow and gateway behaviour
  is unchanged, so the stage 6 sweep that is still running is unaffected.
- **No new dependency:** LangGraph is already used by the shopper workflow.
- **Live use:** one full run on the default catalog is 32 jobs, at about 2 to 4 calls each: roughly
  70 to 130 requests, more than one free-tier day.
  - **When:** live runs go before the stage 6 sweep has finished, by the human's choice
    (2026-12-28). Both share the 100 requests a day, so a day given to the fix runs delays the
    sweep by a day but doesn't change its result.
  - **Approval:** each live run needs the human's approval, with the model and caps stated.
  - **Before then:** a small run (`--limit`) checks the loop end to end.
- Stage 6 must be archived before this change is archived: the `model-gateway` delta builds on
  stage 6's version of that spec.

## Out of scope

- **Reading images:** stage 8. Until then, jobs whose value is only in an image end as `not_found`.
- **Hallucination rate, Fixer traps as an eval set, the Critic against human labels, and comparing
  models:** stage 9. This stage reports counts against the answer key, with no bar and no CI gate.
- **Writing approved values to the catalog, and the approval screen:** stage 11.
- **Resolving conflicts:** the merchant decides those (stage 11).
- **Fixing a value that is present but plausible and wrong:** the gap scan doesn't flag those, so
  there is no job for them.
- **Run B and measuring the fixes' effect on shoppers:** stage 12.
