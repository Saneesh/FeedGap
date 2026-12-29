# Stage 7: Fixer and Critic

Git tag: `stage-07`. OpenSpec change: `stage-07-fixer-critic`.

## What this stage adds

- **Fix jobs:** `fix/jobs.py` turns each gap from the stage 1 scan (`missing`, `invalid_unit`,
  `implausible`) into one job, a (product, field) pair.
- **The Fixer:** one forced tool call, `submit_answer`, that either claims a value with its unit,
  its source (`title`, `bullets` or `description`) and a verbatim quote, or answers not found with
  a reason. Prompt `fixer/v1`.
- **The evidence check:** `fix/evidence.py`, code only. It refuses a claim whose quote isn't in the
  listing, whose number isn't in the quote, whose unit or range is wrong, or whose number the quote
  gives to another field.
- **The Critic:** a second, fresh call, `submit_verdict`, that sees only the field, the claim and
  the product text, and accepts or rejects with a reason. Prompt `critic/v1`.
- **The loop:** a LangGraph `StateGraph`, `fix → check → critique`, with one more round when a
  claim is refused. Each job ends `proposed`, `not_found`, `rejected` or `error`.
- **The proposals file:** `data/fixes/proposals.jsonl`, one line per finished job with its evidence
  and every call's role, prompt, model, tokens, cost and latency. Runs resume from it.
- **A trace per job:** a `fix_job` span with one `model_call` span per call, so Phoenix shows each
  job as one tree.
- **`feedgap fix`:** runs the jobs, with `--limit`, `--dry-run`, `--answer-key` and `--report`.

## Why the problem needs each piece

FeedGap finds the facts an AI shopper can't see. The next step is to propose the missing value, and
a wrong proposal is worse than none: it puts an invented number into the merchant's feed. So every
piece exists to stop a value that the listing doesn't state.

- **A verbatim quote:** it turns "the model says 565 mm" into "the listing says `W565×H870×D600mm`",
  which a person, and code, can check.
- **A code check before the Critic:** models invent evidence in known ways: quoting from memory,
  quoting the right sentence with the wrong number, or quoting depth as width. Code catches these
  for free, every time, and a claim that fails never costs a Critic call.
- **A Critic that doesn't see the Fixer's reasoning:** a judge that reads the argument tends to
  agree with it. Reading only the claim and the text makes it a second, independent reading, and it
  catches what code can't, such as an unlabelled `86 cm` that is really the depth.
- **Two rounds, no more:** a refused claim gets one more try, told exactly why it was refused. That
  catches the common slip at most doubling a job's cost. A model that can't find a value would keep
  guessing in an open loop.
- **A file per run, read back by `--report`:** each call's cost and tokens can be sliced by role,
  prompt and gap kind with no model call, which is how "is the Critic worth its cost?" gets an
  answer.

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

A failed call, or the per-job budget cap, ends the job `error` from any node. A daily rate limit
stops the whole run, and running the same command again finishes it.

## The evidence rules

The check runs all four rules and reports every reason, so round 2 can fix them all at once.

| Rule | Refuses | Example reason |
|---|---|---|
| The quote is in its source | a paraphrase, or a quote from another part of the listing | "The quote 'fits a 565 space' isn't in the description." |
| The number is in the quote | the right sentence with a different number (`60` doesn't match `600`) | "The quote doesn't state 565." |
| Unit and range | a unit of the wrong kind, or a value outside the field's range | "'kg' is a mass, not a length." / "6000 mm is 600 cm, outside the plausible width range 40-65 cm." |
| Not another field's number | a number that the quote labels as another field | "The quote gives 650 mm as the depth, not the width." |

Quotes are compared with case and runs of whitespace ignored, and for bullets the quote must sit
within one bullet point. Numbers are compared as `Decimal`, so `600.0` matches `600`. A compact
form such as `W600` counts, because the letter is a label, not a digit.

**A limit:** the last rule knows only the forms the stage 1 text parser knows (`Height: 85 cm`,
`W600×D650mm`). An unlabelled number is left to the Critic. That is why there are both.

## What the text can answer

The generated catalog plants 32 gaps, 8 of each kind of truth:

| Planted as | Where the true value is | What the Fixer should do |
|---|---|---|
| `missing_text` | the description | propose it, with a quote |
| `missing_image` | only the spec image | not found (images are stage 8) |
| `wrong_unit` | only the spec image | not found |
| `missing_nowhere` | nowhere | not found |

So with text alone, 8 jobs have an answer and 24 should end with no proposal. `--answer-key` counts
a proposal on any of those 24 as wrong, even when the number happens to be right, because the text
doesn't state it.

## Results

All 32 jobs ran live on 2026-12-29 with `groq:openai/gpt-oss-20b` for both roles, prompts
`fixer/v1` and `critic/v1`, on the free tier. They ran before the stage 6 sweep finished, on a day it
wasn't resumed. The first 3 jobs ran on their own first (`--limit 3`) to check the loop end to end.

### What happened

| Outcome | Jobs | What it means |
|---|---|---|
| `proposed` | 4 | A quote that passed the check, accepted by the Critic |
| `not_found` | 24 | The Fixer said the text doesn't state it, in round 1 |
| `rejected` | 4 | Refused by the evidence check in both rounds |
| `error` | 0 | No failed call, and no `tool_use_failed` |

Against the answer key:

```
Answer key: right 4, wrong 0, missed 4, right not found 24, unkeyed 0, not judged 0
```

- **No invented values.** All 24 jobs whose value is only in the image or nowhere ended
  `not_found`, each with the reason "No part of the text states the …". This is the result the
  stage is built for: a wrong proposal is worse than none.
- **The 4 proposals are right**, each with a labelled quote: DW-016 and DW-034 place settings
  (`Place settings 11.`), RF-002 noise (`Noise 33 dB.`) and WM-051 spin speed
  (`Spin speed 1200 rpm.`). The Critic accepted all 4.
- **The 4 misses share one cause.** Each is a dimension written in compact millimetres. The Fixer
  found the right number, then converted it to the pack's unit itself:

  | Job | Claim | Quote | Refused because |
  |---|---|---|---|
  | DW-010 width | 55.5 cm | `W555` | The quote doesn't state 55.5. |
  | WM-024 depth | 62 cm | `D620mm` | The quote doesn't state 62. |
  | WM-033 width | 63.5 cm | `W635×H865×D635mm` | The quote doesn't state 63.5. |
  | WM-048 width | 58 cm | `W580×H875×D465mm` | The quote doesn't state 58. |

  The check was right to refuse: 62 isn't written in `D620mm`. But round 2 sent the same claim
  again every time, because the reason says what is wrong and not what to do. So every compact
  dimension was lost, and every labelled value was found.

### What it cost

```
By role       calls  input  output  reasoning  cost
  critic          4   1835     505        326  $0.00049375
  fixer          36  21686    5600       4151  $0.00539798
By prompt
  critic/v1       4   1835     505        326  $0.00049375
  fixer/v1       36  21686    5600       4151  $0.00539798
By gap kind
  implausible     8   4778     747        467  $0.00099414
  missing        32  18743    5358       4010  $0.00489759
Total            40  23521    6105       4477  $0.00589173
```

- **$0.0059 for 32 jobs**, about 8% of the dry run's $0.0698 ceiling, in 40 requests of the 128
  bounded. The ceiling assumes every job uses two full rounds at the output cap; 28 jobs needed one
  call.
- **By outcome:** a `not_found` job cost about $0.00013 (one call), a `proposed` job $0.00024 (a
  Fixer and a Critic call), and a `rejected` job $0.00047 (two Fixer calls). The rejected jobs cost
  the most and produced nothing: the round 2 retry is only worth its cost if its reason helps.
- **The Critic is cheap here** (10% of the cost), because the evidence check sends it only claims
  that already pass. That is the point of running code first.
- **Per right proposal:** $0.0059 / 4 = $0.0015.
- **Latency:** a median call took 0.7 s. The p95 of 40 s is the gateway waiting on Groq's
  per-minute limit (5 calls needed a second attempt), not the model.

### What to change next, proposed but not made

Changing a prompt needs an eval run to measure it, which is stage 9, so `fixer/v1` stays as it is.
Two cures for the misses, cheapest first:

1. **A refusal reason that says what to do** (code only): when the quote holds the claimed value in
   another unit, say so, such as "The quote states 620 mm, not 62 cm: give the value and unit as
   the quote writes them." Round 2 could then correct the claim, for one more call.
2. **A `fixer/v2` rule:** "Give the value in the unit the quote writes it in. Don't convert it."
   That would fix it in round 1.

Accepting converted values in the check is not on the list: a claim must stay checkable against its
own quote.

### How this maps to a production pipeline

| FeedGap now | Production stand-in |
|---|---|
| Gap scan to fix jobs | A data-quality rule engine that opens enrichment tasks |
| Fixer with a verbatim quote | Grounded extraction with citations |
| Evidence check | Deterministic validators on model output |
| Critic | An LLM judge, or a second annotator |
| Two rounds | Bounded self-correction |
| Proposals file | An enrichment queue awaiting review |
| Budget per job and per run | Per-task and per-tenant spend limits |

## Try it

These need no chat model:

```bash
git checkout stage-07
uv sync
uv run feedgap data generate
uv run feedgap fix data/generated/feed.jsonl --dry-run
uv run pytest tests/fix -v
```

The dry run lists 32 jobs, at most 128 calls, at most $0.0698 at today's prices, and 2 days at 100
requests a day. It calls no model and writes nothing.

These call the fixer and critic models. Each shows its models and caps first:

```bash
uv run feedgap fix data/generated/feed.jsonl --limit 3 --answer-key data/generated/answer_key.json
uv run feedgap fix data/generated/feed.jsonl --answer-key data/generated/answer_key.json
```

The second command skips the jobs already in `data/fixes/proposals.jsonl`, so it also finishes a run
that a daily limit stopped. Then, with no model call:

```bash
uv run feedgap fix --report data/fixes/proposals.jsonl
```

With tracing on (stage 3), each job is one trace in Phoenix: a `fix_job` span with a `model_call`
span per call.

## Left out on purpose

- **Images:** `missing_image` and `wrong_unit` jobs state their value only in the spec image. Reading
  it is stage 8.
- **Conflicts:** both values are already in the listing, so the Fixer can't add evidence. They go to
  the merchant.
- **A quality bar for proposals:** the answer-key counts have no threshold. Stage 9 measures the
  Fixer's and the Critic's rates against human labels and sets one.
- **Prompt tuning:** `fixer/v1` and `critic/v1` are first drafts, run once. Changing them needs an
  eval to measure the change, which is stage 9.
- **Reasoning effort for these roles:** they send none. The shopper's setting came from its own
  sweep, and the sweep showed high effort failing with a forced tool.
- **Parallel jobs:** the free tier's daily limit, not wall time, decides how long a run takes.
- **A JSON response format instead of a forced tool:** it would avoid `tool_use_failed`, but needs a
  new client and replay path. It is a change to propose if the live run shows the error often.
- **Writing the fix into the feed:** proposals wait for a human. Approval is stage 11.

## Exercise

Run the Critic on a different model from the Fixer. Set `FEEDGAP_MODEL_CRITIC` to another model in
your price file, then start from the dry run:

```bash
FEEDGAP_MODEL_CRITIC=<provider:model> uv run feedgap fix data/generated/feed.jsonl --dry-run
```

The `Critic:` line shows the new model, and the cost bound changes with its price. Run 10 jobs live
into a new file (`--out data/fixes/critic-b.jsonl --limit 10 --answer-key ...`), then compare the
two files with `--report`. Does the second Critic reject anything the first accepted, and is the
difference worth its cost per job?
