# Proposal

Learning-path stage: **stage 8, Vision and model per role** (`docs/ROADMAP.md`). Git tag `stage-08`.

## Why

Stage 7's text pass ended `not_found` on 24 of the 32 fix jobs, correctly: 16 of those values are
printed only in the product's spec image, and 8 are stated nowhere. Facts hidden in images are the
core of the problem FeedGap exists for, and the roadmap says image reading is never cut. This stage
reads them, with the same rule as stage 7: no value reaches the merchant without evidence that code
has checked and a second model has accepted.

It is also the first stage where two roles need different kinds of model. The default model,
`gpt-oss-20b`, can't read images, so the `vision` role must have its own model, and FeedGap must
refuse, before any call, a role whose model can't do what that role needs.

## What Changes

- **Transcribe, then quote.** For each image job, the `vision` role's model copies the text of the
  product's spec image into a transcript: one plain-text call per image, cached by the gateway. The
  stage 7 Fixer then works on that transcript as a fourth source, `image`, and the stage 7 evidence
  check checks its quote against it, unchanged in every other rule.
- **A Critic that looks at the image.** A claim from `image` is judged by a Critic on the `vision`
  role's model that sees the field, the claim and the image itself, never the transcript. So a
  misread transcript is caught by a reading that didn't depend on it.
- **Jobs from stage 7's results.** `feedgap fix --images` takes the jobs that the text pass ended
  `not_found`, from the text proposals file. Text stays first because it is cheaper.
- **New prompts:** `transcriber/v1`, `image_critic/v1` and `fixer/v2` (`fixer/v1` with the `image`
  source). The text pass keeps `fixer/v1`, so stage 7's results stay comparable.
- **Model capabilities per role.** The capabilities file gains `vision` and `image_tokens` per
  model. `feedgap fix --images` and `feedgap config check` refuse a `vision` role whose model can't
  read images, naming `FEEDGAP_MODEL_VISION`. The shipped file lists `groq:qwen/qwen3.8-27b`, the
  only production vision model on Groq, checked on 2026-12-29.
- **Images in the gateway.** A call with an image is estimated at the model's image tokens (2,048
  for Qwen) instead of the characters of its base64 data. Counted as characters, a 30 KB image
  estimates at about 13,700 tokens, so the per-job budget would refuse a job's second vision call
  and the rate limiter would run each one alone. Text-only calls estimate exactly as before.
- **Images in traces.** A span records an image part as its path, size and SHA-256, never its
  base64 data.
- **The proposals file, format version 2:** each line also says its pass (`text` or `image`), and an
  image line holds the image's path and the transcript the quote was checked against. Version 1
  lines still read.
- **Answer key, dry run and report** cover the image pass: a value the image states counts as
  stated, and the dry run shows vision and text requests apart, since Groq limits each model
  separately.
- **Roadmap:** the Amazon Berkeley Objects realism check moves from stage 8 to stage 9.

## Capabilities

### New Capabilities
- `image-reading`: turning a product's spec image into a transcript with the `vision` role's model:
  what the call is shown, what it returns, how it is cached, and when there is no image.

### Modified Capabilities
These four were added by `stage-07-fixer-critic`, which is archived before this change.
- `fixer`: image jobs, the transcript as the `image` source, and the `fixer/v2` prompt.
- `evidence-check`: a quote from `image` must be in the transcript.
- `critic`: claims from `image` are judged on the `vision` role's model against the image, with
  `image_critic/v1`.
- `fix-loop`: the image pass, its command, the proposals file's version 2, the answer key, the dry
  run and the report for it.

These exist in `openspec/specs/`:
- `model-clients`: a role's model must have the capabilities its role needs, checked before any
  call.
- `model-gateway`: image parts are estimated at the model's image tokens.
- `tracing`: image parts are recorded by reference, not by content.
- `configuration`: the configuration check says whether the `vision` role's model reads images.

## Impact

- **Code:** new `src/feedgap/fix/vision.py` (transcription and image messages); changes in
  `fix/fixer.py`, `fix/claim.py`, `fix/evidence.py`, `fix/critic.py`, `fix/loop.py`,
  `fix/proposals.py`, `fix/report.py`, `fix/command.py`, `models/clients.py`,
  `models/data/capabilities.json`, `gateway/estimate.py`, `telemetry/attributes.py` and the config
  check. New prompts under `src/feedgap/prompts/`.
- **No change to the shopper, the swarm or the text pass's behaviour.** The stage 6 sweep keeps
  resuming on the same code path: a text-only call's estimate is unchanged, and a test pins it.
- **No new dependency.** Images are read from the feed's folder and sent as base64 data URLs through
  `langchain-groq`, which already sends OpenAI-style content parts.
- **Settings:** none new. `FEEDGAP_MODEL_VISION` already exists; `.env.example` gains the Qwen
  model as its example.
- **Quota and cost:** the vision model has its own free-tier limits (10 requests a minute, 100 a day,
  200,000 tokens a day), separate from `gpt-oss-20b`'s, so the image runs don't take the sweep's
  requests. A full run is at most 72 vision and 48 text requests. Qwen costs $0.80 and $4.00 per
  million input and output tokens, about five and eleven times `gpt-oss-20b`.
- **Archive order:** stage 6, then stage 7, then this change.

## Out of scope

- **Amazon Berkeley Objects**, its listings and photos: moved to stage 9's realism tests. Its small
  photos are 256 px, too small to read, and no source confirms it has appliance listings.
- **Stage 7's millimetre misses** (the Fixer converting `D620mm` to 62 cm itself): stage 9 measures
  the cure.
- **Images in the shopper:** the shopper still reads only the feed, as an AI assistant would.
- **Product photos and several images per product:** the feed has one spec image per product, the
  first in `images`.
- **A second vision provider** and a model comparison: stage 9.
- **Choosing a reasoning effort for the vision model:** no effort is sent, as in stage 7.
- **Writing values back to the feed:** stage 11.
