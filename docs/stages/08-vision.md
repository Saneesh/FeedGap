# Stage 8: Vision and model per role

Git tag: `stage-08`. OpenSpec change: `stage-08-vision`.

## What this stage adds

- **Capabilities per model:** `models/data/capabilities.json` records whether each model reads
  images (`vision`) and what an image costs it in input tokens (`image_tokens`).
  `groq:qwen/qwen3.8-27b` is listed with `vision: true` and 2,048 tokens per image.
- **A capability check per role:** building the `vision` role's client fails when its model doesn't
  read images, naming `FEEDGAP_MODEL_VISION`. `feedgap config check` shows whether the vision model
  reads images.
- **Images in the gateway's estimate:** an image block counts as the model's `image_tokens`, not as
  its 41,000 base64 characters. A message with no image estimates exactly as before.
- **The transcription:** one call on the `vision` model, prompt `transcriber/v1`, that copies the
  spec image's text, one line per table row. The transcript becomes a fourth source, `image`.
- **`fixer/v2`:** the stage 7 Fixer with the transcript as one more source it can quote.
- **The evidence check on transcripts:** a quote from `image` must sit within one line of the
  transcript, as a bullet quote sits within one bullet.
- **The image Critic:** a fresh call on the `vision` model, prompt `image_critic/v1`, that sees the
  field, the claim and the image itself, never the transcript. It gives the same `submit_verdict`.
- **`feedgap fix --images`:** runs the jobs that the text pass ended `not_found`, into
  `data/fixes/image_proposals.jsonl` (format version 2, with `pass`, `image` and `transcript`).
  `--dry-run`, `--limit`, `--answer-key`, `--report` and resume work as in stage 7.
- **Traces:** an image job's trace has the transcription as its first `model_call` span, and its
  `fix_job` span carries `pass: image` and the image path. An image is written in a span as
  `[image images/DW-031.png, 31936 bytes, sha256 …]`, not as its data.

## Why the problem needs each piece

Stage 7 left 24 of 32 jobs `not_found`, and 16 of those have their value printed only in the spec
image. That is the core of the problem: a fact a merchant shows only in a picture is a fact an AI
shopper can't read. Each piece keeps stage 7's rule that a wrong proposal is worse than none.

- **Transcribe, then quote:** code can't read an image, so a vision model that quoted the image
  directly couldn't be checked by code. A transcript gives the evidence check text to search, and
  it keeps the Fixer on the cheap text model.
- **An image Critic that sees the image, not the transcript:** the transcript is a model's output,
  so a misread number would pass the code check. A second reading of the image is the one
  independent check of the one step code can't check.
- **A transcription that doesn't know the field:** it can't bend its reading towards an answer, and
  one transcript serves every field of the product.
- **Only the text pass's `not_found` jobs:** text is about a fifth of the price per call, so text
  goes first, and a job text already answered isn't paid for twice.
- **A capability check before any call:** without it, a run on the default model would send an
  image to a text model and fail on the first job with a provider error.
- **Image tokens in the estimate:** counted by characters, one image looked like 13,700 tokens. The
  $0.02 job cap would then refuse a job's second vision call, and the rate limiter would run each
  call alone.

## The flow

```mermaid
flowchart LR
    TEXT[text pass results<br/>proposals.jsonl] -->|not_found| JOBS[image jobs]
    JOBS --> IMG{first image<br/>exists?}
    IMG -->|no| NF[not_found]
    IMG -->|yes| TR[transcription<br/>vision · transcriber/v1]
    TR -->|empty| NF
    TR --> FIX[Fixer<br/>fixer · fixer/v2<br/>sees the transcript]
    FIX -->|not found| NF
    FIX -->|claim| CHECK[evidence check<br/>quote in one transcript line]
    CHECK -->|pass| CRIT[image Critic<br/>vision · image_critic/v1<br/>sees the image]
    CHECK -->|fail, round 1| FIX
    CRIT -->|reject, round 1| FIX
    CRIT -->|accept| PROP[proposed]
    CHECK -->|fail, round 2| REJ[rejected]
    CRIT -->|reject, round 2| REJ
    NF --> FILE[image_proposals.jsonl]
    PROP --> FILE
    REJ --> FILE
```

The transcription runs once, before round 1; round 2 reuses it. A claim quoting the listing's text
instead goes to the stage 7 Critic on the text model. A failed call or the per-job cap ends the job
`error`, and a daily limit stops the run, which the same command then finishes.

## The transcript as evidence

The transcript is evidence of a different kind from the listing's text: the merchant wrote the
text, but a model wrote the transcript. So the stage checks it twice, in two ways:

| Check | Catches | Can't catch |
|---|---|---|
| Evidence check (code) | a quote that isn't in the transcript, a number that isn't in the quote, a wrong unit or range, another field's number | a transcript that misread the image |
| Image Critic (model, on the image) | a transcript line that doesn't match the image | a misreading it shares with the transcription |

Both the transcription and the image Critic run on the same model, so they can share a blind spot.
Stage 9 measures how often both miss, against a second vision model.

## Capabilities per role

Each role (`default`, `persona`, `fixer`, `vision`, `critic`, `guard`) names its own model. The
`vision` role must name one that reads images:

```
$ uv run feedgap config check
vision   groq:openai/gpt-oss-20b    key present, reads no images: image fix runs refuse to start until FEEDGAP_MODEL_VISION names a model that does

$ uv run feedgap fix data/generated/feed.jsonl --images --dry-run
Configuration problems:
  - The 'vision' role's model groq:openai/gpt-oss-20b doesn't read images. Set FEEDGAP_MODEL_VISION to a model that does, such as: groq:qwen/qwen3.8-27b.
```

`config check` doesn't fail on it, because the shopper and the text pass need no vision model; only
`--images` refuses. The image Critic runs on the `vision` model but records its calls under the role
`critic`, so the report shows what each job of the pipeline cost.

Groq documents tool calls with images only with `tool_choice: "auto"`. A probe of one request on
2026-12-30 showed it accepts a forced tool with an image too, so the image Critic forces
`submit_verdict`, as stage 7's Critic does.

## Results

All 24 image jobs ran live on 2026-12-30 on the free tier: transcription and image Critic on
`groq:qwen/qwen3.8-27b`, Fixer on `groq:openai/gpt-oss-20b`, prompts `transcriber/v1`, `fixer/v2`
and `image_critic/v1`. The first 3 jobs ran on their own (`--limit 3`) to check the loop end to
end. The rest stopped five times, once on a command timeout and four times on Groq's daily
request limit for the Fixer's model, which the stage 6 sweep shares. Each resume skipped the jobs
already written.

### What happened

| Outcome | Jobs | What it means |
|---|---|---|
| `proposed` | 16 | A quote from the transcript that passed the check, accepted by the image Critic |
| `not_found` | 8 | The transcript has no line for the field |
| `rejected` | 0 | |
| `error` | 0 | No failed call, and no `tool_use_failed` |

```
Answer key: right 16, wrong 0, missed 0, right not found 8, unkeyed 0, not judged 0
```

- **Every value printed only in the image was found.** All 16 jobs whose value is in the image
  (8 `missing_image`, 8 `wrong_unit`) were proposed with the true value, each in one round, with
  a quote such as `Height 87.5 cm`.
- **No invented values.** All 8 `missing_nowhere` jobs ended `not_found`: DW-001 width,
  DW-019 noise, DW-028 height, DW-058 place settings, RF-008 total capacity, RF-041 depth,
  WM-018 capacity and WM-039 depth.
- **Stage 7's millimetre miss didn't arise:** the images give each value in the field's own unit,
  so the Fixer had nothing to convert.
- **Three transcripts doubled the table.** For RF-020, RF-035 and WM-060, Qwen copied the table
  correctly, then added a second, jumbled reading, with labels and values on separate lines and
  the title cut in two (`Nordvik Pure Fric` / `dge Freezer`). All three proposals were still right, because their
  quotes came from the clean lines. But a lone line such as `75 cm` has no label, so the evidence
  check's last rule can't tell which field it belongs to, and only the image Critic would stand
  between it and a wrong proposal.

### What it cost

```
By role       calls  input  output  reasoning  cost
  critic         16  37536     917          -  $0.0336968
  fixer          24  17190    2538       1385  $0.003361
  vision         24  47016    1180          -  $0.034952
Total            64  101742    4635          -  $0.0720098
```

- **$0.072 for 24 jobs**, about 14% of the $0.5227 dry-run ceiling. The ceiling assumes
  two full rounds at the output cap; every job here needed one round.
- **What the file leaves out:** four vision calls (RF-035, WM-012, WM-039, WM-060) and one Fixer
  call show `cached: true` at $0. Each was paid once, in a run that stopped before the job finished,
  and a stopped job writes no line. Counting them, the stage spent about $0.079.
- **By outcome,** counting only jobs whose calls were all paid: a `not_found` job cost about
  $0.0019 (a transcription and a Fixer call), a `proposed` job about $0.0040 (plus the image
  Critic). That is 15 times stage 7's text job: the
  image's 2,048 tokens on a model that costs about 5 times as much per input token ($0.80 against
  $0.17 a million).
- **The vision model is 95% of the cost.** The Fixer, on the text model, is 5%. Transcribing once
  and quoting with the cheap model is what keeps it there: a vision Fixer would pay for the image
  in every round.
- **No thinking cost:** Groq reported no reasoning tokens for Qwen, and its replies were 35 to 100
  tokens. The Fixer's 1,385 reasoning tokens cost less than a tenth of a cent.
- **Per right proposal:** $0.072 / 16 = $0.0045.
- **Latency:** a median call took 0.8 s. Each job took about a minute, because the gateway's own
  limit of 8,000 tokens a minute held one of each job's vision calls until the minute had room.
  That keeps the run under Qwen's limit of the same size: no call needed a retry.
- **Daily limits:** Qwen's 100 requests a day were never the limit. The Fixer's model was, because
  it shares its 100 requests a day with the stage 6 sweep.

### What to change next, proposed but not made

Changing a prompt needs an eval run to measure it, which is stage 9, so the prompts stay as they
are. Two cures for the doubled transcripts, cheapest first:

1. **A rule in the evidence check** (code only): a quote from `image` must carry a label, so a lone
   `75 cm` line is refused with a reason that asks for the labelled line.
2. **A `transcriber/v2` rule:** "Copy the table once. Keep each row's label and value on one line."

### How this maps to a production pipeline

| FeedGap now | Production stand-in |
|---|---|
| Spec image transcription | Document AI or OCR on product media |
| Quote checked against a transcript | Grounding against extracted text spans |
| Image Critic on the image | A second model or a human checking the source document |
| Capabilities file per model | A model registry with declared capabilities |
| Per-role model settings | Model routing by task |

## Try it

These need no chat model:

```bash
git checkout stage-08
uv sync
uv run feedgap data generate
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap config check
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap fix data/generated/feed.jsonl --images --dry-run
uv run pytest tests/fix tests/models -v
```

The dry run needs stage 7's results in `data/fixes/proposals.jsonl` (run `feedgap fix` first). It
lists 24 image jobs, at most 120 calls: 72 on Qwen (24 transcriptions, 48 image Critic calls) and 48
Fixer calls, at most $0.5227 at today's prices and 305,078 vision tokens. It calls no model and
writes nothing.

These call the models. Each shows its models and caps first:

```bash
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap fix data/generated/feed.jsonl --images --limit 3 --answer-key data/generated/answer_key.json
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap fix data/generated/feed.jsonl --images --answer-key data/generated/answer_key.json
```

The second command skips the jobs already in `data/fixes/image_proposals.jsonl`, so it also finishes
a run a daily limit stopped. Then, with no model call:

```bash
uv run feedgap fix --report data/fixes/image_proposals.jsonl --answer-key data/generated/answer_key.json
```

With tracing on (stage 3), each image job is one trace in Phoenix: a `fix_job` span labelled
`pass: image`, then the transcription, the Fixer and the image Critic as `model_call` spans.

## Left out on purpose

- **Amazon Berkeley Objects photos:** a realism check on real listings and photos moves to stage 9,
  with the evals that can tell whether the pipeline holds up on them.
- **Stage 7's millimetre misses:** the 4 `rejected` text jobs stay rejected. Their cure, a clearer
  refusal reason or a `fixer/v2` rule, needs stage 9's evals to measure.
- **More than one image per product:** the generated catalog has one spec image each.
- **A second vision model:** Groq offers one in production. Stage 9 compares models.
- **Reasoning effort for Qwen:** none is sent, as in stage 7; the run showed no reasoning cost.
- **A quality bar for image proposals:** the answer-key counts have no threshold yet. Stage 9 sets
  one.
- **Writing the fix into the feed:** proposals wait for a human. Approval is stage 11.

## Exercise

The evidence check's last rule refuses a number the quote labels as another field. Does it catch an
unlabelled one? Take RF-020's doubled transcript from `data/fixes/image_proposals.jsonl` and write a
test that checks the claim "width 75 cm, from the image, quote `75 cm`" against it with
`check_claim`.

The claim is wrong: 75 cm is RF-020's depth. Does the code check refuse it? If not, which part of
the pipeline is left to catch it, and what would it cost to make the code catch it instead?
