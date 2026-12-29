# Design

## Context

See proposal.md for why. The state this stage starts from:

- **The gap scan** (stage 1) returns `Gap(product_id, field, kind, detail)` with kinds `missing`,
  `invalid_unit` and `implausible`. On the default catalog (seed default, 60 products), it finds the
  32 planted gaps: 8 each of `missing_text`, `missing_image`, `missing_nowhere` and `wrong_unit`.
  The 8 conflicts are reported by the separate conflict check, not as gaps.
- **Where the truth is:**
  - only `missing_text` states its value in text (the description, sometimes as `W600×D650mm`);
  - `missing_image` and `wrong_unit` state it only in the spec image;
  - `missing_nowhere` states it nowhere.

  So with text alone, 8 jobs have an answer to find and 24 should end without a proposal.
- **The text-value parser** (`scan/text_values.py`) finds labelled values (`Height: 85 cm`), compact
  dimensions (`W600×D650mm`) and labelled triples, converted to the pack's unit. On purpose, it
  ignores a number with no label: deciding which field such a number belongs to is the Fixer's job.
- **The gateway** (stages 5 and 6) gives every call caching, a shared rate limit, retries (including
  one retry for `output_parse_failed`), budget caps per run and per batch, replay, telemetry and a
  `CallContext` whose `RunContext.runner` labels the caller.
- **The model client:** it is built from settings, including `FEEDGAP_REASONING_EFFORT`. Config
  already defines the roles `fixer` and `critic` with `FEEDGAP_MODEL_FIXER` and
  `FEEDGAP_MODEL_CRITIC`.
- **The shopper workflow** (stage 5) is a LangGraph `StateGraph` whose model steps bind one tool
  with `tool_choice` set to that tool. That makes each step return exactly one structured answer.
- **Seen in the stage 6 sweep (2026-12-28):** `workflow/high/3` ended 3 runs with Groq's HTTP 400
  `tool_use_failed` ("Tool choice is required, but model did not call a tool"). The model, thinking
  hard, sometimes answers in plain text instead of calling the forced tool. Low and medium effort
  showed none in the first 41 runs.
- **The quota:** Groq's free tier allows 100 requests a day, and the stage 6 sweep needs it for
  several more days.

## Goals / Non-Goals

**Goals:**

- No proposal reaches the merchant without a quote that code has found in the listing and that a
  second model has accepted.
- A Fixer that invents a value is caught by the answer-key comparison now, on the 24 jobs whose
  value isn't in the text, before stage 9 measures it properly.
- Every call's cost, tokens, prompt and model can be sliced from the proposals file and the traces.
- All of it is tested with fake models. A live run is a separate, approved step.

**Non-Goals:**

- Tuning the prompts until they clear a bar. Stage 9 sets the bar.
- Running jobs in parallel. The free tier's daily limit binds, not wall time.
- Choosing a reasoning effort for the Fixer or the Critic. They send none in this stage (decision
  10).

## The flow

```mermaid
flowchart LR
    SCAN[gap scan] --> JOBS[fix jobs<br/>product × field]
    JOBS --> FIXER[Fixer call<br/>fixer/v1]
    FIXER -->|not found| NF[not_found]
    FIXER -->|claim| CHECK[evidence check<br/>code only]
    CHECK -->|pass| CRITIC[Critic call<br/>critic/v1]
    CHECK -->|fail, round 1| FIXER
    CRITIC -->|accept| PROP[proposed]
    CRITIC -->|reject, round 1| FIXER
    CHECK -->|fail, round 2| REJ[rejected]
    CRITIC -->|reject, round 2| REJ
    NF --> FILE[proposals.jsonl]
    PROP --> FILE
    REJ --> FILE
```

A call that fails, or a budget cap, ends the job `error` from any node.

## Decisions

### 1. Jobs come from the gap scan

Each `missing`, `invalid_unit` or `implausible` gap is one job, in product then pack field order.

- **Why:** the scan is code-only, instant and exact on the forms it knows (stage 1). It needs no
  shopper runs, so it uses none of the quota the sweep needs.
- **Alternatives:**
  - only the fields that stage 5's loss classifier blamed in a Run A batch: closer to the roadmap's
    story, but it needs a live swarm batch first, and it fixes only what one batch happened to hit.
    Stage 12 links losses to fixes.
  - every required field of every product: most calls would re-confirm values that are already
    there.
- **Conflicts aren't jobs:** both values are in the listing, so the Fixer can't add evidence. Only
  the merchant knows which is right.

### 2. One structured call per Fixer step, through a forced tool

The Fixer binds one tool, `submit_answer`, with `tool_choice` set to it, as the workflow does. Its
arguments are a pydantic model:
- `found: bool`;
- when found: `value` (a decimal string), `unit`, `source` (`title`, `bullets` or `description`)
  and `quote`;
- when not found: `reason`.

Arguments that don't validate become a failed evidence check, with pydantic's message as the
reason, so round 2 can correct them.

- **Why:** this reuses what is already proven: the gateway's cache keys, replay, token counting and
  the tool-call path through `langchain-core`. One tool with a `found` flag is easier for a small
  model than choosing between two tools.
- **Alternatives:**
  - the provider's JSON-schema response format: it avoids `tool_use_failed`, but needs a new client
    path, new cache-key and replay handling, and a check of Groq's current docs and of the
    `langchain-groq` support.
  - an agent with tools to read fields: more calls per job for text that fits in one message.
  - free text parsed by a regular expression: fragile.

### 3. The evidence check is code, and it runs before the Critic

The rules, in this order, all reported:
1. **The quote is in its source:** both are lowercased and whitespace runs collapsed. For bullets,
   the quote must be within a single bullet point.
2. **The number is in the quote:** the number must appear as a whole number token, compared as a
   `Decimal`, so `600.0` matches `600` and `60` doesn't match `600`. A compact form such as `W600`
   counts, because the letter is a label, not a digit.
3. **Unit and range:** the unit is of the field's kind (`packs/units.kind_of`), and the value
   converted to the pack's unit is inside the field's range.
4. **Not another field's number:** `find_values` (the text-value parser) is run on the quote. If it
   labels the claimed number, after conversion, as a different field, the check fails.

- **Why:** each rule catches a known way a model invents evidence: quoting from memory, quoting the
  right sentence with the wrong number, or quoting depth for width. Code is free, instant and
  deterministic, so it runs first and saves the Critic call.
- **Alternatives:** the Critic alone (it costs a call each time, and is itself a model); fuzzy quote
  matching (it would let a paraphrase count as evidence).
- **A limit:** rule 4 knows only the forms the parser knows. An unlabelled `86 cm` passes rule 4 and
  is left to the Critic. That is the point of having both.

### 4. The Critic sees the claim, not the Fixer's reasoning

The Critic starts a fresh conversation with `critic/v1` as its system prompt. One message gives the
field (name, kind, unit), the claim (value, unit, source, quote) and the product's title, bullets
and description. It binds one tool, `submit_verdict(accept: bool, reason: str)`.

- **Why:** a Critic that reads the Fixer's argument tends to agree with it. Judging the claim against
  the text alone makes it a second, independent reading.
- **Alternatives:** showing the Fixer's reasoning (cheaper to agree, easier to talk into agreeing);
  a different model by default (truer independence, but it needs a second provider key or model,
  and model per role is stage 8). `FEEDGAP_MODEL_CRITIC` already allows one.
- **A verdict that can't be read counts as a reject:** the safe failure is no proposal.

### 5. The loop is a LangGraph StateGraph with two rounds

Nodes: `fix`, `check` and `critique`; a finished job goes to LangGraph's `END`. Conditional edges
route on the last answer and the round number. The state is a `TypedDict` holding the job, the round, the rounds so far and the
outcome. The model calls go through a small steps object, as in `shop/workflow.py`.

- **Why:**
  - the roadmap names LangGraph as FeedGap's one orchestrator;
  - the workflow already uses it, so the pattern and its tests exist;
  - stage 11 needs its pause and resume for the human approval step.
- **Alternatives:** a plain Python loop (less to learn now, but stage 11 would rewrite it into a
  graph anyway); an unbounded loop until accept (cost with no ceiling, and a model that won't find
  the value would keep guessing).
- **Two rounds:** one correction catches the common slip, such as the wrong number from the right
  quote or a unit typo, at most doubling a job's cost. A job that fails twice is a signal for stage
  9, not something to keep retrying.

### 6. Round 2 tells the Fixer what was wrong

Round 2 sends the same system prompt and product message, then round 1's answer (as the assistant's
tool call) and a tool result listing every reason it was refused: the evidence check's or the
Critic's. The Critic's reason is passed on but its prompt is not, and round 2's claim is checked and
criticised from scratch.

- **Why:** a refusal without a reason invites the same answer again. Keeping round 1 in the
  conversation lets the Fixer correct rather than restart.
- **Alternatives:** a fresh conversation with a note (it loses the exact claim that was refused).

### 7. Outcomes

`proposed`, `not_found`, `rejected` or `error`, exactly one per job (see the fix-loop spec). A
not found answer in round 2 ends the job `not_found`: the Fixer withdrew rather than guessed, which
the prompt asks for.

### 8. The proposals file is the record

JSON Lines at `data/fixes/proposals.jsonl` (git-ignored with the rest of `data/`), one object per
finished job, appended and flushed after each job. Each line has:
- `format_version: 1`, the job (merchant, product, field, gap kind), the outcome, the trace ID and
  the run ID;
- for `proposed`: value, unit, source and quote;
- `rounds`: for each round, its calls and the check's result. Each call records role, prompt ID,
  model, tokens (input, output, reasoning), cost, latency, cached and the answer.

Resume matches on (merchant, product, field) and skips those jobs.

- **Why:** stage 11's approval screen needs exactly this: what to change, the evidence, and how it
  was decided. A flat file is easy to inspect and diff.
- **Alternatives:**
  - new tables in the run store: that means format version 4 and a migration, while stage 6's sweep
    is still writing to it. Stage 11 can import the file into its audit tables.
  - one file per job: harder to read as a whole.
- **Observability:** each line holds the slicing fields, by role, prompt, model, outcome, tokens and
  latency, and the trace holds the messages. `feedgap fix --report FILE` prints the cost, calls and
  outcomes grouped by role and by gap kind, from the file alone.

### 9. Jobs run one at a time, each a run for the budget

Each job gets a run ID and a `RunContext` with runner `fixer` or `critic`, no persona, no batch and
the feed's merchant. The gateway's per-run budget (`FEEDGAP_RUN_BUDGET`, default $0.02) caps each
job. The whole fix run is capped at `FEEDGAP_BATCH_BUDGET` (default $0.50) by the swarm's rule: a
job starts only when the spending so far plus one job's cap still fits, so no job is cut off part
way and the run can't pass its cap. A daily rate limit stops the run, and resume finishes it.

- **Why:** one at a time keeps the code simple and the order deterministic. The rate limit, not the
  concurrency, decides how long a run takes on the free tier.
- **Alternatives:** the swarm scheduler with workers (faster on a paid plan, more code to test now);
  a batch cap checked before each call, which would end the job in progress `error` half done.

### 10. No reasoning effort, and models by role

The Fixer's client is built for the `fixer` role and the Critic's for the `critic` role. Both are
built with no reasoning effort, whatever `FEEDGAP_REASONING_EFFORT` says, because that setting is
the shopper's choice from stage 6's sweep.

- **Why:** the sweep showed that high effort with a forced tool can fail. Sending no effort uses
  Groq's default (`medium` on GPT-OSS models). Stage 9 measures the Fixer and the Critic, and can
  add a setting per role then.
- **Alternatives:** reusing the shopper's setting (it couples two roles that are measured
  separately); a new `FEEDGAP_FIXER_EFFORT` setting now (a setting with no measurement behind it).

### 11. Comparing with the answer key

The answer key's problem for (product, field) gives the true value, its unit and its `sources`.
"The text states it" means the sources include `description`, `bullets` or `title`. The proposed
value is converted to the pack's unit and compared as a `Decimal`. The counts are right, wrong,
missed, right not found and unkeyed, and the wrong ones are listed.

- **Why:** it reuses the golden set from stage 1, and it shows hallucinations now instead of in
  stage 9.
- **The counts aren't a bar:** there is no threshold and no gate. Stage 9 adds the rates and the
  Critic's agreement with human labels.

### 12. Dry run and estimates

`--dry-run` lists the jobs. It counts at most 4 calls a job (two rounds of Fixer and Critic), and
estimates cost with the gateway's token estimate on the real first-round messages, priced with the
price file. It states the free-tier requests and days, using `FEEDGAP_RATE_RPD` as the sweep does.

### 13. Production mapping

| FeedGap now | Production stand-in |
|---|---|
| Gap scan to fix jobs | A data-quality rule engine that opens enrichment tasks |
| Fixer with a verbatim quote | Grounded extraction with citations |
| Evidence check | Deterministic validators on model output |
| Critic | An LLM judge, or a second annotator |
| Two rounds | Bounded self-correction |
| Proposals file | An enrichment queue awaiting review |
| Budget per job and per run | Per-task and per-tenant spend limits |

### 14. Where the code lives

- `src/feedgap/fix/`:
  - `jobs.py`: jobs from gaps;
  - `fixer.py`: the Fixer's messages, tool and answer;
  - `evidence.py`: the evidence check;
  - `critic.py`: the Critic's messages, tool and verdict;
  - `loop.py`: the graph and outcomes;
  - `proposals.py`: the file, with resume;
  - `report.py`: the summary, the answer-key comparison and `--report`;
  - `command.py`: the CLI.
- `src/feedgap/prompts/fixer/v1.md` and `src/feedgap/prompts/critic/v1.md`.
- `feedgap fix` in `cli.py`.

## Risks / Trade-offs

- [The forced tool fails with `tool_use_failed`] → It ends the job `error` and is counted. If it
  happens often in the live run, stage 9 measures the cure: a lower effort, a retry, or a JSON
  response format. Each is a design change to propose, not to slip in.
- [The Fixer and the Critic share a model, and so its blind spots] → The evidence check is
  independent of both. `FEEDGAP_MODEL_CRITIC` allows another model, and stage 9 compares them.
- [The evidence check is strict about quotes, so a near-verbatim quote fails] → Round 2 gets the
  reason and can copy it exactly. The trade is deliberate: a paraphrase isn't evidence.
- [A value written in words or with an unusual unit] → The check refuses it. The synthetic catalog
  doesn't use such forms. ABO listings may, and stage 9 measures this.
- [The answer key only knows planted problems] → Gaps that weren't planted count as unkeyed rather
  than right or wrong.
- [The quota is held by the stage 6 sweep] → Everything here is tested with fakes. The live runs
  take days the sweep isn't resumed, by the human's choice, and each needs approval.

## Migration Plan

1. No change to stored data. The proposals file is new, under `data/fixes/`.
2. No new setting: the roles' model settings and the budgets already exist.
3. Code in the shopper, the workflow and the gateway's call path is not changed, so resuming the
   stage 6 sweep runs the same code. The `model-gateway` delta only widens which callers and runners
   are allowed.
4. Stage 6 is archived before this change.

## Open Questions

- **The prompts' exact wording:** it is drafted in task 2 and reviewed with the first live run. The
  specs fix only what each prompt must say: answer not found rather than guess, and quote exactly.
