# shopper-agent Specification

## Purpose

Runs one AI shopper on one mission against a feed: the model reads the request, uses the shopper tools,
and returns a structured pick, within a step limit, leaving a full record of what it did.

## Requirements

### Requirement: Missions
FeedGap SHALL ship a missions file. Each mission has an ID, a category, the request in a customer's
words, and its requirements in structured form (field, operator, value, unit). Loading SHALL fail,
naming the mission, when a requirement's field, operator or unit doesn't fit the category's pack.

#### Scenario: Shipped missions
- **WHEN** the missions are loaded
- **THEN** there is at least one mission per category, and every requirement fits its pack

#### Scenario: Requirement on an unknown field
- **WHEN** a dishwasher mission requires `colour`
- **THEN** loading fails, naming the mission and `colour`

### Requirement: Structured pick
The shopper's final answer SHALL be a pick with: a product ID or none, the requirements it confirmed,
the requirements it could not confirm, and its reasons. A pick naming a product that isn't in the feed
or not in the mission's category SHALL be rejected and the reason returned to the model.

#### Scenario: Valid pick ends the run
- **WHEN** the model submits a pick for a dishwasher in the feed on a dishwasher mission
- **THEN** the run ends with outcome `picked` and that pick

#### Scenario: Pick of an unknown product
- **WHEN** the model submits a pick for `DW-999`, which isn't in the feed
- **THEN** the model receives an error naming `DW-999` and the run continues

#### Scenario: No suitable product
- **WHEN** the model submits a pick with no product
- **THEN** the run ends with outcome `no_pick` and the requirements it could not confirm

### Requirement: The loop always stops
The loop SHALL call the model with the prompt, the mission request, the tools and every earlier step,
run each tool call it makes, and repeat. It SHALL stop when a valid pick is submitted or when the step
limit is reached. One step is one model call. A reply with no tool call SHALL be answered with a
reminder to use the tools or submit a pick, and counts as a step.

#### Scenario: Step limit
- **WHEN** the model keeps calling search and never submits a pick, with a step limit of 4
- **THEN** the run ends after 4 model calls with outcome `step_limit` and no pick

#### Scenario: Several tool calls in one step
- **WHEN** one model reply asks for two tool calls
- **THEN** both run, and both results are sent back before the next model call

#### Scenario: Plain text reply
- **WHEN** the model replies with text and no tool call
- **THEN** the next model call includes a reminder to use the tools or submit a pick

### Requirement: Run record
Every run SHALL return a run ID unique to that run, its mission ID, the provider, the model, the
prompt ID, the time it started (UTC), the outcome, the pick if any, and each step.

#### Scenario: Record of a picked run
- **WHEN** a run searches, reads a product and then picks it
- **THEN** its record has 3 steps, provider `groq`, the prompt ID `shopper/v1`, outcome `picked`, and
  each step's start time, model call duration and token counts

#### Scenario: Each run has its own ID
- **WHEN** the same mission runs twice
- **THEN** the two records have different run IDs

### Requirement: Step record
Each step SHALL hold its tool calls and results, its reply's ID, when its model call started (UTC),
how long the call took, the finish reason, and the input, output, reasoning and cache-read input
tokens, as the provider reported them. A value the provider didn't report SHALL be empty, not zero.

#### Scenario: Timing comes from the clock
- **WHEN** a run uses a test clock that advances 2 seconds during each model call
- **THEN** every step's model call duration is 2 seconds, and each step's start time is later than
  the one before

#### Scenario: Reply cut off by the token cap
- **WHEN** the provider reports finish reason `length` and 120 cache-read input tokens for a step
- **THEN** that step records finish reason `length` and 120 cache-read tokens, and its reply ID

#### Scenario: Reasoning tokens not reported
- **WHEN** the provider reports input and output tokens but no reasoning tokens
- **THEN** the step's reasoning token count is empty

### Requirement: A model error ends the run cleanly
When the model call fails after the client's own retries, the run SHALL end with outcome `error` and the
error message, keeping the steps so far.

#### Scenario: Provider failure
- **WHEN** the second model call raises an error
- **THEN** the run ends with outcome `error`, one completed step, and the error text

### Requirement: Shop command
`feedgap shop <mission-id> [--feed FILE] [--max-steps N]` SHALL load the configuration, the feed
(`data/generated/feed.jsonl` by default) and the mission, print the model, prompt ID and step limit
before the first model call, then print each step and the outcome. It SHALL exit non-zero, before any
model call, when the configuration, feed or mission is invalid.

#### Scenario: Unknown mission
- **WHEN** `feedgap shop no-such-mission` runs
- **THEN** it exits non-zero, listing the known mission IDs, and makes no model call

#### Scenario: Run with a fake model
- **WHEN** the command runs with a scripted model that searches and picks
- **THEN** it prints the model, the prompt ID, the step limit, each step and the pick, and exits 0

### Requirement: Shop command exit code
After a run, `feedgap shop` SHALL exit 0 when the run ends `picked`, `no_pick` or `step_limit`, and 1
when it ends `error`, so a script can tell a failed model call from a shopper's answer.

#### Scenario: Model call fails
- **WHEN** the command runs with a scripted model whose call raises an error
- **THEN** it prints the steps so far, the outcome `error` and the error text, and exits 1
