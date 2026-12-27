# Spec Delta

## MODIFIED Requirements

### Requirement: Run events as JSON lines
A shopper run SHALL write one JSON object per line for each event: `run_started`,
`model_call_finished`, `model_call_failed`, `model_call_retried`, `rate_limit_waited`, `cache_hit`,
`budget_reached`, `tool_call_finished`, `run_finished` and `trace_export_failed`. Each line SHALL hold
the UTC time, the level, the event name, the run ID, the trace ID and, when the run has them, the batch
ID, persona ID and runner, plus the event's own fields.

#### Scenario: Events of a picked run
- **WHEN** a scripted run searches, reads a product and picks it
- **THEN** the log has, in order, `run_started`, three `model_call_finished` and three
  `tool_call_finished` lines, and `run_finished` with outcome `picked`, each with the run's ID and
  trace ID

#### Scenario: A retry and a wait
- **WHEN** a call waits 2 seconds for the rate limit and then fails once with HTTP 429 before its reply
- **THEN** the log has `rate_limit_waited` with 2 seconds and `model_call_retried` with attempt 1 and
  the error, before `model_call_finished`

## ADDED Requirements

### Requirement: Batch events
The swarm SHALL log `batch_started` (batch ID, cell count, caps), `cell_finished` (batch ID, cell,
run ID, outcome, cost) and `batch_finished` (batch ID, status, runs saved, cost) to the same log file.

#### Scenario: A batch of two
- **WHEN** a batch of 2 scripted cells finishes
- **THEN** the log has one `batch_started`, two `cell_finished` and one `batch_finished` with status
  `done`
