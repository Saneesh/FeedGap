# Spec Delta

## ADDED Requirements

### Requirement: The image pass
An image job SHALL first transcribe its image, then run the same rounds as a text job: the Fixer
with the transcript, the evidence check, and, for a checked claim, the Critic, with at most two
rounds and the same four outcomes. The transcription SHALL be made once per job, before round 1, and
SHALL NOT be repeated in round 2.

#### Scenario: Accepted in round 1
- **WHEN** an image job's transcript states the value, the Fixer quotes it from `image` and the
  image Critic accepts it
- **THEN** the job ends `proposed` after three calls: transcription, Fixer and Critic

#### Scenario: A value the image doesn't state
- **WHEN** the image has no row for the job's field and the Fixer answers not found
- **THEN** the job ends `not_found` after two calls: transcription and Fixer

### Requirement: The image pass command
`feedgap fix FEED --images` SHALL run the image jobs. It SHALL read the text pass's results from
`--text-results` (default `data/fixes/proposals.jsonl`) and write to `--out` (default
`data/fixes/image_proposals.jsonl`). `--limit`, `--dry-run`, `--answer-key`, resume, the budgets
and the daily-limit stop SHALL work as they do for the text pass.

#### Scenario: A small image run
- **WHEN** `feedgap fix FEED --images --limit 3` runs after the text pass
- **THEN** three image jobs run and their lines are appended to `data/fixes/image_proposals.jsonl`

### Requirement: The image pass's checks before any call
Before any model call, `feedgap fix FEED --images` SHALL fail, exiting non-zero, when the text
results file is missing or unreadable, or when the `vision` role's model can't read images.

#### Scenario: No text results
- **WHEN** `feedgap fix FEED --images` runs and the text results file doesn't exist
- **THEN** it exits non-zero naming the file and saying to run `feedgap fix FEED` first, and no call
  is made

#### Scenario: A vision role that can't read images
- **WHEN** the `vision` role falls back to `groq:openai/gpt-oss-20b`
- **THEN** the command exits non-zero naming `FEEDGAP_MODEL_VISION`, and no call is made

### Requirement: Image lines in the proposals file
The proposals file SHALL be at format version 2. Each line SHALL also record its pass, `text` or
`image`. An image job's line SHALL record the image's path and its transcript, and its transcription
call SHALL be recorded with its role, prompt ID, model, tokens, cost, latency and whether it was
cached, as every call is. A version 1 line SHALL still be read, as a `text` line.

#### Scenario: An image job's line
- **WHEN** an image job ends
- **THEN** its line has pass `image`, the image path, the transcript, and the transcription call
  first in round 1's calls

#### Scenario: Stage 7's file
- **WHEN** a version 1 proposals file is read
- **THEN** each line reads as pass `text`

### Requirement: The answer key for the image pass
With `--answer-key`, an image job's value SHALL count as stated when the answer key's sources for it
include `image` or a text source. The counts and the list of wrong proposals SHALL be as for the
text pass.

#### Scenario: A value only in the image
- **WHEN** an image job whose answer key sources are `image` ends `proposed` with the true value
- **THEN** it counts as right

#### Scenario: A value stated nowhere
- **WHEN** a `missing_nowhere` image job ends `proposed`
- **THEN** it counts as wrong, and the summary lists it

### Requirement: The image pass's dry run
`--images --dry-run` SHALL list the image jobs and give upper bounds: at most one transcription and
two image Critic calls per job on the vision model, and two Fixer calls on the fixer model. It SHALL
state the requests and free-tier days for each model apart, at `FEEDGAP_RATE_RPD` requests a day per
model, and the cost at today's prices. It SHALL call no model and write nothing.

#### Scenario: Dry run on the default catalog
- **WHEN** `feedgap fix FEED --images --dry-run` runs after the text pass on the default catalog
- **THEN** it lists 24 jobs, at most 72 vision and 48 fixer requests, and says no model was called
