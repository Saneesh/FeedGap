# Tasks

Stop for review at three checkpoints:

1. After group 2: capabilities, images in the gateway and traces, the three prompts, the
   transcription, the image Fixer, the evidence rule and the image Critic, all pure code with fakes.
2. After group 4: the image pass in the loop, the proposals file's version 2 and
   `feedgap fix --images` with its checks, dry run, answer key and report, all tried with fake
   models.
3. After group 5: the probe, the live runs, the roadmap, the stage doc and the decisions.

Live runs use the vision model, whose free-tier quota is separate from `gpt-oss-20b`'s, plus the
fixer model for at most 48 requests. Each live run needs the human's approval, with the models and
caps stated first, on a day the sweep isn't resumed if the fixer requests would crowd it.

Every file written in this stage explains itself for a reader new to Python, and each new idea (the
transcript as evidence, the image Critic's independence, capabilities per role) states its purpose
where it is first used. No unit test calls a chat model, sleeps for real, or opens a network
connection. No file in `shop/` or `swarm/` changes, and the gateway changes only in the estimate,
pinned for text-only calls (task 1.4).

## 1. Capabilities, and images in the gateway and traces

- [x] 1.1 First failing tests: the capabilities file's models may have `vision` and `image_tokens`;
  `groq:qwen/qwen3.8-27b` reads images at 2,048 tokens; a model without the fields, and a model the
  file doesn't list, reads none. Add the fields to the model in `models/clients.py` and the Qwen
  entry, with its source and check date, to `capabilities.json`. Verify: the tests pass, and every
  stage 6 effort test passes unchanged.
- [x] 1.2 First failing tests: building the `vision` role's client on `groq:openai/gpt-oss-20b`
  fails with a message naming `vision`, the model, `FEEDGAP_MODEL_VISION` and
  `groq:qwen/qwen3.8-27b`; on Qwen it builds, with no network. Other roles are unchecked. Implement
  the check in `chat_model_for`. Verify: the tests pass.
- [x] 1.3 First failing tests: `feedgap config check` says on the `vision` line whether its model
  reads images, names `FEEDGAP_MODEL_VISION` when it doesn't, and exits 0 either way. Implement it.
  Add the commented `FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b` example to `.env.example`. Verify:
  the tests pass, and every configuration test passes unchanged.
- [ ] 1.4 First failing tests: a message with an image block is estimated at the model's image tokens
  plus the rest by characters; a 30 KB image estimates near 2,100 tokens, not 13,700; a text-only
  shopper call's estimate equals a value recorded before the change (a pinned number). Implement it
  in `gateway/estimate.py`, taking the image tokens from the call's model. Verify: the tests pass,
  and every gateway, shopper and swarm test passes unchanged.
- [ ] 1.5 First failing tests: in span attributes an image block becomes
  `[image <path>, <bytes> bytes, sha256 <hex>]` and no span attribute holds base64 data; text messages
  are recorded as before. Implement it in `telemetry/attributes.py`. Verify: the tests pass, with
  spans checked in memory.

## 2. Prompts, the transcription, the image Fixer and the image Critic, without a model

- [ ] 2.1 First failing tests: `transcriber/v1`, `image_critic/v1` and `fixer/v2` load through the
  prompt loader. `transcriber/v1` asks for the image's text as written, one line per table row, and
  names no field; `image_critic/v1` says to judge only against the image; `fixer/v2` says what
  `fixer/v1` says and adds the `image` source. Write the three files. Verify: the tests pass, and
  `fixer/v1` is unchanged (its file's hash is pinned).
- [ ] 2.2 First failing tests: in `src/feedgap/fix/vision.py`, a job's image is the product's first
  image resolved against the feed's folder; a product with no image, or a missing file, gives a
  reason naming it; the transcription messages are the prompt and one image block as a
  `data:image/png;base64,...` URL, with no text from the job, the feed line or the answer key; a
  reply's text is the transcript, and an empty reply is unreadable. Implement it. Verify: the tests
  pass.
- [ ] 2.3 First failing tests: an image job's Fixer messages add the transcript under a heading that
  says a model transcribed it from the spec image, and don't hold the image; `submit_answer` accepts
  `image` as a source in an image job and refuses it in a text job; the calls record `fixer/v2`.
  Implement it in `fix/fixer.py` and `fix/claim.py`. Verify: the tests pass, and every stage 7 Fixer
  test passes unchanged.
- [ ] 2.4 First failing tests: a quote from `image` passes only within one transcript line, after
  lowercasing and collapsing whitespace; a quote across two lines fails, saying it isn't in any one
  line of the image's transcript; `Depth 63.5 cm` quoted for the width fails naming the depth.
  Implement it in `fix/evidence.py`. Verify: the tests pass, and every stage 7 evidence test passes
  unchanged.
- [ ] 2.5 First failing tests: the image Critic's messages hold the field, the claim and the image,
  and no transcript text beyond the quote; the prompt is `image_critic/v1` and the role is `critic`;
  the tool is bound forced or `auto` by one setting in code; with `auto`, a reply with no tool call
  is a reject whose reason says the verdict couldn't be read. Implement it in `fix/critic.py`.
  Verify: the tests pass, and every stage 7 Critic test passes unchanged. **Stop for review
  (checkpoint 1).**

## 3. The image pass in the loop and the file

- [ ] 3.1 First failing tests, with scripted models: an image job transcribes once before round 1,
  then runs the stage 7 rounds; accepted in round 1 is three calls (vision, fixer, critic); a value
  the image doesn't state is two calls and `not_found`; round 2 doesn't transcribe again; no image
  or an empty transcript ends `not_found` with no Fixer call; a failed transcription ends `error`; a
  text claim in an image job still goes to the stage 7 Critic. Implement it in `fix/loop.py`.
  Verify: the tests pass, and every stage 7 loop test passes unchanged.
- [ ] 3.2 First failing tests: an image job's trace has its transcription as the first LLM span, role
  `vision`, prompt `transcriber/v1`, then the stage 7 spans; a second job on the same image records
  its transcription as cached. Implement it. Verify: the tests pass, with spans checked in memory.
- [ ] 3.3 First failing tests: new lines are format version 2 with `pass`; an image line holds the
  image path and the transcript, and its transcription call comes first in round 1; a version 1 file
  reads with every line as `text`; resume works per file. Implement it in `fix/proposals.py`.
  Verify: the tests pass, and stage 7's `data/fixes/proposals.jsonl` still reads.
- [ ] 3.4 First failing tests: image jobs are the text results' `not_found` jobs in their order; a
  `proposed`, `rejected` or `error` job, or one missing from the file, makes none; on the default
  catalog with stage 7's results there are 24. Implement it in `fix/jobs.py`. Verify: the tests
  pass.

## 4. `feedgap fix --images`

- [ ] 4.1 First failing tests: `--images` runs the image jobs from `--text-results` into `--out`
  (default `data/fixes/image_proposals.jsonl`), with `--limit`, resume, the budgets and the
  daily-limit stop as in the text pass; before any call it fails, exiting non-zero, when the text
  results file is missing (saying to run `feedgap fix FEED` first) or unreadable, or the `vision`
  role can't read images; the header names the vision model and its prompts. Implement it in
  `fix/command.py`. Verify: the tests pass, with fake models.
- [ ] 4.2 First failing tests: `--images --dry-run` lists the jobs and gives, per model, the most
  requests, the free-tier days at `FEEDGAP_RATE_RPD`, and the vision tokens; the cost bound counts
  images at their image tokens; with stage 7's results it lists 24 jobs, at most 72 vision and 48
  fixer requests; it calls no model and writes nothing. Implement it. Verify: the tests pass.
- [ ] 4.3 First failing tests: with `--answer-key`, an image job counts the value as stated when the
  sources include `image` or a text source; a `missing_nowhere` job that ends `proposed` counts as
  wrong and is listed; the text pass's counts are unchanged. Implement it in `fix/report.py`.
  Verify: the tests pass.
- [ ] 4.4 First failing tests: `--report` on an image file shows the `vision` role and the prompts
  `transcriber/v1`, `fixer/v2` and `image_critic/v1` as rows, and the outcomes by pass. Implement it.
  Verify: the tests pass, and the stage 7 report tests pass unchanged.
- [ ] 4.5 Try it: with `FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b`, run `feedgap fix
  data/generated/feed.jsonl --images --dry-run` and `feedgap config check`, with no model call, and
  save both outputs in the scratchpad. Run ruff format, ruff check, pyright and pytest. **Stop for
  review (checkpoint 2).**

## 5. Probe, live runs and docs

- [ ] 5.1 With the human's approval (model and caps stated): one image Critic call on Qwen with the
  tool forced, on one spec image, at most 2 requests. If Groq accepts it, keep the forced setting; if
  it refuses with a 400, switch the setting to `auto`. Record the result in design decision 4 and
  verify with the task 2.5 tests.
- [ ] 5.2 With the human's approval: run `feedgap fix data/generated/feed.jsonl --images --limit 3
  --answer-key data/generated/answer_key.json`. Verify: 3 jobs in the image file, a trace per job
  with the transcription first, and the summary's counts. Report any `tool_use_failed` and the
  reasoning tokens by role.
- [ ] 5.3 With the human's approval: run all 24 image jobs with `--answer-key`, resuming across days
  if a daily limit stops it. Verify: every job is in the file, and the summary and the `--report`
  output are saved in the scratchpad. Report the wrong proposals one by one, and each
  `missing_nowhere` job's outcome, without changing the prompts.
- [ ] 5.4 Update `docs/ROADMAP.md`: stage 8 reads spec images; the Amazon Berkeley Objects realism
  check (text and photos) moves to stage 9's row. Verify: the stages table reads that way.
- [ ] 5.5 Write `docs/stages/08-vision.md`: what the stage adds and why the problem needs each piece,
  the flow (Mermaid), the transcript as evidence, capabilities per role, the live results with cost
  by role and model, the production mapping, Try it, Left out on purpose, and an exercise.
- [ ] 5.6 Add a "Stage 8: Vision and model per role" section to `docs/decisions.md`, one entry for
  each design decision, with the alternatives considered.
- [ ] 5.7 Run ruff format, ruff check, pyright, pytest and `openspec validate stage-08-vision
  --strict`. Summarise the stage and suggest the git tag `stage-08`; the human creates it. **Stop for
  review (checkpoint 3).**

## Workflow follow-up

- Archive stage 6, then stage 7, before archiving this change.
- Archive this change after the human has reviewed and tagged it.
