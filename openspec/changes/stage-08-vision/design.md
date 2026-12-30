# Design

## Context

See proposal.md for why. The state this stage starts from:

- **Stage 7's text pass** wrote `data/fixes/proposals.jsonl`: 32 jobs, 4 proposed, 4 rejected, 24
  `not_found`. The 24 are the 8 `missing_image`, 8 `wrong_unit` and 8 `missing_nowhere` jobs, one
  product each, so 24 images.
- **The spec images** (`data/generated/images/*.png`, about 30 KB, 800×600) are clean tables with
  the product name, a "Specifications" heading and one row per field, such as `Width | 55.5 cm`. A
  `missing_nowhere` product's image has no row for that field. A `wrong_unit` product's image has the
  true value, while the feed holds the value 10 times off (875 cm).
- **The vision model:** Groq's only production vision model is `qwen/qwen3.8-27b`. It costs $0.80
  and $4.00 per million input and output tokens, each image counts as 2,048 input tokens, and it
  takes up to 3 images and 20 MB a request. Its free-tier limits are 10 requests a minute, 100 a
  day, 8,000 tokens a minute and 200,000 a day, separate from `gpt-oss-20b`'s. Groq documents tool
  calls with images only with `tool_choice: "auto"` (all checked on 2026-12-29).
- **The client:** `langchain-groq` 1.2.1 already converts LangChain image content blocks into Groq's
  `image_url` parts, so an image goes in a `HumanMessage` as a base64 data URL.
- **The gateway estimate** counts one token per three characters of the serialised messages. A 30 KB
  PNG is about 41,000 base64 characters: about 13,700 estimated tokens, against 2,048 real ones.
- **The capabilities file** (`models/data/capabilities.json`, stage 6) lists reasoning efforts per
  model. The configuration's roles already include `vision`, with `FEEDGAP_MODEL_VISION`.
- **The stage 6 sweep** is still resuming from this working tree, so the shopper's code path must
  behave exactly as it does now.

## Goals / Non-Goals

**Goals:**

- A value printed only in the image becomes a proposal with a quote that code has found in a
  transcript and that a second, image-reading call has confirmed against the image.
- A value the image doesn't state ends `not_found`. The 8 `missing_nowhere` jobs measure that.
- A misconfigured `vision` role fails before the first call, with the setting to change.
- Image calls are costed, traced and sliced like text calls, by role, prompt and model.

**Non-Goals:**

- Tuning `transcriber/v1`, `image_critic/v1` or `fixer/v2` to a bar. That is stage 9.
- Reading more than the first image of a product.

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
    FIX -->|claim| CHECK[evidence check<br/>quote in transcript]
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

## Decisions

### 1. Transcribe, then quote

The vision model first turns the image into text, and the stage 7 Fixer quotes that text. The
human chose this.

- **Why:** stage 7's strongest guarantee is that code checks the quote against the source. A vision
  model that quotes an image directly can't be checked by code, because code can't read the image.
  A transcript gives the check something to read. It also keeps the Fixer on the cheap text model:
  one vision call per image instead of one per Fixer round.
- **Alternatives:** a vision Fixer that reads the image and quotes it (fewer calls, but the code
  check could only test the unit, the range and that the number is in the quote, leaving the quote's
  existence to the Critic); OCR software such as Tesseract (a system dependency, and no help with a
  photo later).
- **The risk it moves:** a transcript is a model's output, so a misread number would pass the code
  check. Decision 3 is the answer.

### 2. The transcription is plain text, with no tool

`transcriber/v1` asks for the image's text copied as written, one line per table row, and nothing
else. The reply's text is the transcript. An empty reply ends the job `not_found`.

- **Why:** copying text needs no structure, and a plain reply avoids the open question of whether
  Groq accepts a forced tool with an image (decision 4). One line per row matches the evidence
  check's rule that a quote from `image` sits in one line, as a bullet quote sits in one bullet.
- **Alternatives:** a tool returning rows as label and value pairs (structure the Fixer doesn't
  need, and a forced tool call with an image); asking for only the job's field (the transcription
  would then know what it is looking for, and could "find" it).
- **The field is kept out on purpose:** a transcription that doesn't know the field can't bend its
  reading towards an answer, and one transcript serves every field of the product.

### 3. The image Critic sees the image, not the transcript

The image Critic gets the field, the claim and the image, with `image_critic/v1`, on the `vision`
role's model. It doesn't get the transcript.

- **Why:** the transcript is what a misread would corrupt. A Critic that reads the image afresh is
  an independent check of the one step code can't check, as stage 7's Critic was independent of the
  Fixer's reasoning.
- **Alternatives:** the stage 7 Critic on the transcript (cheap and text-only, but it would only
  confirm the transcript against itself); the Critic seeing both (it would tend to trust the text).
- **Shared model:** the transcription and the image Critic use the same model, so they can share a
  blind spot. They are separate calls with different tasks, and stage 9 compares a second vision
  model. Using the `vision` role, not `critic`, keeps the text Critic on the cheap model.

### 4. A forced verdict tool if Groq accepts it with an image, checked first

The image Critic binds `submit_verdict`, as stage 7's does. Groq documents tool calls with images
only with `tool_choice: "auto"`. The first live step is a probe of two requests: one forced tool call
with an image. If it works, the image Critic forces the tool. If Groq refuses it, the image Critic
binds the tool with `auto`, and a reply with no tool call counts as a reject (the critic spec
already says so).

- **Why decide both ways now:** the probe's answer then changes one setting, not the design, and the
  safe failure is the same either way: no proposal.
- **Alternatives:** JSON mode, which Groq documents with images (a new client path, and replay of a
  new kind of reply); always `auto` (it may answer in text more often, losing proposals).
- **Probe result (2026-12-30):** Groq accepted the forced tool with an image. One request on
  `qwen/qwen3.8-27b`, the image Critic judging DW-031's width (48.5 cm) against its spec image: HTTP
  200, one `submit_verdict` call, accept with the right reason, 2,347 input and 67 output tokens,
  $0.00215. `IMAGE_CRITIC_FORCES_TOOL` stays `True`; the `auto` request was not needed.

### 5. Image jobs come from the text pass's results

`--images` reads `--text-results` and takes the jobs that ended `not_found`. The human chose this.

- **Why:** text is about a fifth of the price per call, so text goes first. A `rejected` text job
  had a claim from the text, and stage 9 measures its cure; giving it to the image would hide that
  miss. An `error` job should be rerun as text first.
- **Alternatives:** every gap job (double work on jobs text settled); only the gap kinds whose truth
  is in images (that uses the answer key's knowledge, which a real run doesn't have).

### 6. `fixer/v2` for image jobs, `fixer/v1` kept for text

`fixer/v2` is `fixer/v1` with one more source, `image`, described as a transcript a model made from
the spec image. The tool's `source` field accepts `image` in image jobs only.

- **Why:** a prompt file is never edited once used (stage 2), and stage 7's results were made with
  `fixer/v1`. Keeping v1 for text keeps those results reproducible from the response cache.
- **Alternatives:** moving the text pass to v2 too (it changes stage 7's cache keys and results for
  no gain on text jobs).
- **A known weakness carried over:** stage 7's Fixer converted millimetres itself. The images give
  values in the field's own unit, so it shouldn't arise here. Stage 9 handles it.

### 7. Capabilities per model, checked per role

`capabilities.json` gains `vision` (bool) and `image_tokens` (int) per model, and lists
`groq:qwen/qwen3.8-27b` with `vision: true` and `image_tokens: 2048`. Building the `vision` role's
client fails when its model has no `vision`. `feedgap config check` shows it, and exits 0.

- **Why:** without the check, a run on the default model would send an image to a text model and
  fail on the first job with a provider error. Checked when the client is built, it fails before any
  call, naming the setting. The file already records what each model accepts, so this is one more
  field, not a new mechanism.
- **Alternatives:** asking the provider's models API (a network call at startup, and Groq's doesn't
  report vision); trusting the user's setting (the failure is late and unclear).
- **The configuration check doesn't fail:** the shopper and the text pass need no vision model, so
  an unset `FEEDGAP_MODEL_VISION` is a warning there, and an error only for `--images`.

### 8. Images in the estimate, with text left exactly as it was

`estimated_input_tokens` counts each image content block as the model's `image_tokens` and the rest
of the message by characters, as before. The model comes from the call's context.

- **Why:** at about 13,700 estimated tokens, a vision call's budget bound is about $0.015, so the
  $0.02 job cap would refuse a job's second vision call. The rate limiter would also run each one
  alone, since it is above the 8,000 tokens a minute. Groq counts 2,048 per image.
- **The sweep:** a message with no image block serialises and estimates byte for byte as before. A
  test pins one shopper call's estimate to its current value, so the sweep's resumes keep the same
  behaviour.
- **Alternatives:** raising `FEEDGAP_RUN_BUDGET` for image runs (it hides the error and still
  serialises the limiter); estimating every model by its tokenizer (stage 5 chose a safe bound).

### 9. Images in messages and traces

The image is read from the feed's folder and sent as a base64 data URL (`data:image/png;base64,...`).
In span attributes, an image block is written as `[image images/DW-010.png, 30634 bytes, sha256
…]`. The proposals file records the path, not the data.

- **Why:** a URL would need a server for local files. Base64 data in a span would put 41 KB per call
  into Phoenix and make traces hard to read. The SHA-256 still ties a span to the exact image.
- **The cache key keeps the data:** it hashes what the model reads, so a changed image is a new key.

### 10. One transcription per job, made free by the response cache

Each image job makes its own transcription call, before round 1. A second job on the same image hits
the gateway's response cache and is recorded as cached.

- **Why:** the call is in the job's trace and the job's line, so each job's evidence stands alone,
  and the cache makes repeats free with no new state. On the default catalog each product has one
  image job, so it matters only for products with two gaps.
- **Alternatives:** a transcripts file shared by jobs (new state to keep in step with the cache).

### 11. A separate image proposals file, at format version 2

Image jobs go to `data/fixes/image_proposals.jsonl`. Every line written from now on is version 2
with `pass`, and an image line adds `image` and `transcript`. Version 1 lines read as `pass: text`.

- **Why:** resume matches on (merchant, product, field), and an image job has the same key as its
  text job. One file per pass keeps resume, the answer-key counts and `--report` working per pass,
  and stage 7's file stays untouched.
- **Alternatives:** one file with a pass in the key (resume, the counts and the report would all
  need to filter); rewriting stage 7's file to version 2 (a migration for one field).

### 12. The answer key and the dry run per pass

In the image pass a value counts as stated when the answer key's sources include `image` or a text
source. The dry run gives upper bounds per model: 1 transcription and 2 Critic calls per job on the
vision model, 2 Fixer calls on the fixer model, each with its own days at `FEEDGAP_RATE_RPD`.

- **Why:** Groq limits each model separately, so one total would mislead. On the default catalog that
  is at most 72 vision requests (one day) and 48 fixer requests.
- **The tokens a day:** 72 vision calls of about 3,000 tokens is near the 200,000-token daily limit.
  The dry run states the vision tokens too, against no setting: a daily token limit, if hit, stops
  the run the same way the request limit does.

### 13. No reasoning effort, as in stage 7

The vision model is called with no reasoning effort, so Groq's default applies.

- **Why:** stage 7's decision 10 still holds: a setting needs a measurement behind it. Qwen has a
  thinking mode, so the live run reports reasoning tokens by role, and stage 9 can measure a lower
  effort if they dominate the cost.

### 14. Production mapping

| FeedGap now | Production stand-in |
|---|---|
| Spec image transcription | Document AI or OCR on product media |
| Quote checked against a transcript | Grounding against extracted text spans |
| Image Critic on the image | A second model or a human checking the source document |
| Capabilities file per model | A model registry with declared capabilities |
| Per-role model settings | Model routing by task |

### 15. Where the code lives

- `src/feedgap/fix/vision.py`: the image path for a product, the image message, the transcription
  and its result.
- Changes in `fix/fixer.py`, `fix/claim.py` (the `image` source), `fix/evidence.py`, `fix/critic.py`
  (the image Critic's messages), `fix/loop.py` (the transcription before round 1),
  `fix/proposals.py` (version 2), `fix/report.py`, `fix/command.py` (`--images`,
  `--text-results`).
- `models/clients.py` and `models/data/capabilities.json`; `gateway/estimate.py`;
  `telemetry/attributes.py`; the configuration check.
- Prompts: `src/feedgap/prompts/transcriber/v1.md`, `image_critic/v1.md` and `fixer/v2.md`.

## Risks / Trade-offs

- [The transcription misreads a number] → The image Critic reads the image itself. Stage 9 measures
  how often both miss.
- [Groq refuses a forced tool with an image] → Decision 4: the probe decides, and `auto` with a
  no-tool reply as a reject is already specified.
- [Qwen's thinking mode makes calls expensive] → Reasoning tokens are reported by role. The per-job
  cap ($0.02) bounds a job, and the dry run bounds the run.
- [The vision model's 200,000 tokens a day] → A full run may stop on it. Resume finishes the run
  the next day, as with the request limit.
- [One limiter for two models] → The gateway has one rate limiter for the process, set by
  `FEEDGAP_RATE_RPM` and `FEEDGAP_RATE_TPM`. It counts both models' calls together, which is
  stricter than Groq's per-model limits, so it errs slow, not over. At 30 a minute it is above
  Qwen's 10, so a 429 can happen; the gateway already retries it. `FEEDGAP_RATE_RPM=10` avoids it.
- [The model list changes] → `capabilities.json` and `prices.json` carry their check dates. A
  removed model fails at its first call with the provider's message.

## Migration Plan

1. The capabilities file gains two optional fields; existing entries default to `vision: false` and
   no image tokens.
2. New proposals lines are version 2; version 1 lines keep reading.
3. No change to the run store or the response cache format.
4. `.env.example` gains `FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b` as a commented example.
5. Stages 6 and 7 are archived before this change.

## Open Questions

- **The prompts' exact wording:** drafted in the tasks and reviewed with the first live run, as in
  stage 7. The specs fix only what each must say.
