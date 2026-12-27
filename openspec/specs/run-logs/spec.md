# run-logs Specification

## Purpose

Writes a timestamped, machine-readable line for each thing that happens in a run, linked to the run
and its trace, so an event found in the log leads straight to the full trace.

## Requirements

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

### Requirement: Event fields
`model_call_finished` SHALL hold the step number, the duration, the finish reason, the tokens and the
cost; `tool_call_finished` the tool name and whether the result was an error; `run_finished` the
outcome, step count, total tokens and total cost; `model_call_failed` the error text.

#### Scenario: A failed model call
- **WHEN** a run's second model call raises an error
- **THEN** the log has a `model_call_failed` line at level error with the error text, then
  `run_finished` with outcome `error`

### Requirement: Log file location and level
The shop command SHALL append its log lines to `feedgap.log.jsonl` in the run store's folder. The
level is `info` by default and can be set with `FEEDGAP_LOG_LEVEL` (`debug`, `info`, `warning`,
`error`); any other value is a configuration error. Log lines SHALL never contain an API key.

#### Scenario: Two runs append to one file
- **WHEN** the shop command runs twice
- **THEN** the log file holds the events of both runs, each with its own run ID

#### Scenario: Warning level hides routine events
- **WHEN** `FEEDGAP_LOG_LEVEL=warning` is set and a run completes without errors
- **THEN** the log has no lines from that run

### Requirement: Batch events
The swarm SHALL log `batch_started` (batch ID, cell count, caps), `cell_finished` (batch ID, cell,
run ID, outcome, cost) and `batch_finished` (batch ID, status, runs saved, cost) to the same log file.

#### Scenario: A batch of two
- **WHEN** a batch of 2 scripted cells finishes
- **THEN** the log has one `batch_started`, two `cell_finished` and one `batch_finished` with status
  `done`
