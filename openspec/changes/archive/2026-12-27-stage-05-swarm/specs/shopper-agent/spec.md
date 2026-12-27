# Spec Delta

## MODIFIED Requirements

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

### Requirement: Shop command exit code
After a run, `feedgap shop` SHALL exit 0 when the run ends `picked`, `no_pick`, `step_limit` or
`budget`, and 1 when it ends `error`, so a script can tell a failed model call from a shopper's answer.

#### Scenario: Model call fails
- **WHEN** the command runs with a scripted model whose call raises an error
- **THEN** it prints the steps so far, the outcome `error` and the error text, and exits 1

#### Scenario: Run stopped at its budget
- **WHEN** the run ends `budget`
- **THEN** the command prints the steps so far and the outcome `budget`, and exits 0

## ADDED Requirements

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
