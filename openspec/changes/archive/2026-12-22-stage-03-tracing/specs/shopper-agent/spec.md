# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
