# shopper-agent Specification

## Purpose

Runs one AI shopper on one mission against a feed: the model reads the request, uses the shopper tools,
and returns a structured pick, within a step limit, leaving a full record of what it did.

## Requirements

### Requirement: Missions
FeedGap SHALL ship one missions file. Each mission has an ID, a category, the request in a customer's
words, its requirements in structured form (field, operator, value, unit), and whether it is a `core`
mission. Loading SHALL fail, naming the mission, when a requirement's field, operator or unit doesn't
fit the category's pack.

#### Scenario: Shipped missions
- **WHEN** the missions are loaded
- **THEN** there are 30 missions, 10 per category, 6 of them `core` (2 per category), and every
  requirement fits its pack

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
Every run SHALL return a run ID unique to that run, its trace ID, its mission ID, the provider, the
model, the prompt ID, fingerprints of the prompt text and of the tool descriptions the model was
given, the code version, the price file version, the time it started (UTC), the outcome, the pick if
any, and each step.

#### Scenario: Record of a picked run
- **WHEN** a run searches, reads a product and then picks it
- **THEN** its record has 3 steps, provider `groq`, the prompt ID `shopper/v1`, outcome `picked`, and
  each step's start time, model call duration and token counts

#### Scenario: Each run has its own ID
- **WHEN** the same mission runs twice
- **THEN** the two records have different run IDs

#### Scenario: Fingerprints follow the text
- **WHEN** two runs use the same prompt ID with prompt texts that differ by one word
- **THEN** their prompt fingerprints differ, and runs with identical prompt texts and tools have equal
  fingerprints

### Requirement: Step record
Each step SHALL hold its tool calls and results, its reply's ID, when its model call started (UTC),
how long the call took, the finish reason, the input, output, reasoning and cache-read input tokens,
as the provider reported them, and the call's cost. A value the provider didn't report, or a cost
that can't be computed, SHALL be empty, not zero.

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

#### Scenario: Step cost from the price file
- **WHEN** a run uses a model the price file lists, and a step reports its input and output tokens
- **THEN** the step's cost is the cost of those tokens at that model's prices

### Requirement: A model error ends the run cleanly
When the model call fails after the gateway's retries, the run SHALL end with outcome `error` and the
error message, keeping the steps so far. When the gateway stops the run at its budget cap, the run
SHALL end with outcome `budget`, keeping the steps so far.

#### Scenario: Provider failure
- **WHEN** the second model call raises an error that isn't retried
- **THEN** the run ends with outcome `error`, one completed step, and the error text

#### Scenario: Budget reached
- **WHEN** the gateway refuses the third call because of the run cap
- **THEN** the run ends with outcome `budget` and two completed steps

### Requirement: Shop command
`feedgap shop <mission-id> [--feed FILE] [--max-steps N] [--prompt ID]` SHALL load the configuration,
the feed (`data/generated/feed.jsonl` by default), the mission and the prompt (`shopper/v2` by default),
print the model, prompt ID, step limit and text search method before the first model call, then print
each step and the outcome. It SHALL exit non-zero, before any model call, when the configuration, feed,
mission or prompt is invalid.

#### Scenario: Unknown mission
- **WHEN** `feedgap shop no-such-mission` runs
- **THEN** it exits non-zero, listing the known mission IDs, and makes no model call

#### Scenario: Run with a fake model
- **WHEN** the command runs with a scripted model that searches and picks
- **THEN** it prints the model, the prompt ID, the step limit, each step and the pick, and exits 0

#### Scenario: Default and earlier prompt
- **WHEN** the command runs with no `--prompt`, and again with `--prompt shopper/v1`
- **THEN** the first run records prompt `shopper/v2` and the second `shopper/v1`, and both are given
  the same five tools

#### Scenario: Unknown prompt
- **WHEN** the command runs with `--prompt shopper/v99`
- **THEN** it exits non-zero, naming `shopper/v99` and the versions that exist, and makes no model
  call

#### Scenario: Text search method printed
- **WHEN** the command runs with embeddings and the reranker off
- **THEN** the header says text search is keyword only, with no reranker, before the first model call

### Requirement: Shop command exit code
After a run, `feedgap shop` SHALL exit 0 when the run ends `picked`, `no_pick`, `step_limit` or
`budget`, and 1 when it ends `error`, so a script can tell a failed model call from a shopper's answer.

#### Scenario: Model call fails
- **WHEN** the command runs with a scripted model whose call raises an error
- **THEN** it prints the steps so far, the outcome `error` and the error text, and exits 1

#### Scenario: Run stopped at its budget
- **WHEN** the run ends `budget`
- **THEN** the command prints the steps so far and the outcome `budget`, and exits 0

### Requirement: Shop command records the run
After a run, `feedgap shop` SHALL save the run to the run store (`--store FILE` to choose another),
print the run's total cost (or that it has none) and its trace ID, and send its spans before exiting.
A run that can't be saved SHALL still be printed, and the command SHALL then exit 1, naming the store.

#### Scenario: Run saved and traced
- **WHEN** the command runs a scripted mission that picks, with spans collected in memory
- **THEN** the run is in the store under its run ID, the output shows its cost and trace ID, and the
  collected spans belong to that trace

#### Scenario: Store can't be written
- **WHEN** the store path is a folder that can't be written
- **THEN** the run is printed, the command exits 1, and the message names the store path

### Requirement: The shopper has five tools
Every shopper run SHALL give the model the tools `list_fields`, `search_products`, `search_text`,
`get_product` and `submit_pick`, whatever its prompt version.

#### Scenario: Tools of a run
- **WHEN** a run starts with prompt `shopper/v2`
- **THEN** the model is given exactly those five tools

### Requirement: Run context in the record
Every run record SHALL also hold a fingerprint of the feed, the persona ID and persona fingerprint
(empty without a persona), the runner (`agent` or `workflow`), the batch ID and repeat number (empty
outside a batch), and the merchant ID.

#### Scenario: Record of an agent run outside a batch
- **WHEN** `feedgap shop` runs a mission with no persona
- **THEN** the record has runner `agent`, no persona, no batch, merchant `demo` and the feed's
  fingerprint

#### Scenario: Feed fingerprint follows the feed
- **WHEN** two runs use feeds generated with different seeds
- **THEN** their feed fingerprints differ

### Requirement: Shop with a persona or the workflow
`feedgap shop` SHALL accept `--persona ID` (none by default) and `--runner agent|workflow` (`agent` by
default), print the persona, the runner and the run budget in its header before the first model call,
and exit non-zero before any model call for an unknown persona.

#### Scenario: Persona and runner
- **WHEN** the command runs with `--persona careful/v1 --runner workflow` and a scripted model
- **THEN** the header names the persona, the runner and the run budget, and the run records both

#### Scenario: Unknown persona
- **WHEN** the command runs with `--persona picky/v1`
- **THEN** it exits non-zero, naming the personas that exist, and makes no model call

### Requirement: A prompt prefix the provider can cache
Each model call of a run SHALL start with the previous call's messages, unchanged, and add only new
messages at the end. Runs with the same prompt, persona and tools SHALL send the same system message
and the same tool schemas, holding no run ID, batch ID, repeat or time, so the provider's prompt
cache can reuse that shared beginning.

#### Scenario: Each call extends the last
- **WHEN** a scripted run makes 3 model calls
- **THEN** the messages of each call begin with all the messages of the call before, unchanged

#### Scenario: Two runs share their beginning
- **WHEN** two runs of different missions use the same prompt, persona and tools, in different
  batches and repeats
- **THEN** both send the same system message and the same tool schemas
