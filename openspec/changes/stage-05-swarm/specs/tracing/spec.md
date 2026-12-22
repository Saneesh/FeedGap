# Spec Delta

## MODIFIED Requirements

### Requirement: Run span attributes
The run span SHALL carry the run ID, mission ID, prompt ID, persona ID, runner, batch ID, repeat
number, merchant ID, outcome, the customer's request as its input, and the pick as its output. A
value the run doesn't have (no persona, no batch) SHALL be left out. When the run ends `error`, the
span's status SHALL be error with the error text.

#### Scenario: A failed run
- **WHEN** a run's second model call raises an error
- **THEN** the run span's status is error with the error text, and its outcome attribute is `error`

#### Scenario: A batch run
- **WHEN** a workflow run with persona `careful/v1` runs as repeat 2 of batch `B1` on merchant `demo`
- **THEN** its run span carries those five values

#### Scenario: A run without a persona
- **WHEN** a run has no persona and no batch
- **THEN** its run span has no persona or batch attribute

## ADDED Requirements

### Requirement: Gateway attributes on model call spans
Each model call span SHALL carry whether the reply came from the cache, the number of attempts, and
the seconds spent waiting for the rate limit. A call the gateway refused for the run's budget SHALL
not produce a model call span; the run span's outcome says `budget`.

#### Scenario: A cached call
- **WHEN** a model call's reply comes from the cache
- **THEN** its span says cached, with 0 attempts to the provider and cost 0

#### Scenario: A retried call
- **WHEN** a call succeeds on its third attempt after waiting 1.5 seconds for the rate limit
- **THEN** its span has 3 attempts and a rate-limit wait of 1.5 seconds
