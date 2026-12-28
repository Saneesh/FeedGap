# Spec Delta

## ADDED Requirements

### Requirement: The reasoning effort is part of the cache key
The response cache key SHALL include the call's reasoning effort, with "none" for an unset effort,
so replies made at different efforts are never mixed.

#### Scenario: Two efforts
- **WHEN** the same messages are sent once with effort `low` and once with effort `high`
- **THEN** the two calls have different cache keys, and the second is not a cache hit

### Requirement: Replay mode
The gateway SHALL have a replay mode in which every call is answered from a given set of recorded
replies by cache key. A call with no recorded reply SHALL fail as unrecorded, without calling a
model. In replay mode the gateway SHALL make no rate-limit waits and no retries, and SHALL price
each reply's recorded tokens with today's price file.

#### Scenario: Replayed call
- **WHEN** a call's cache key is in the recordings
- **THEN** the reply is the recorded one, with 1 attempt, 0 seconds waited, and the cost of its
  recorded tokens at today's prices

#### Scenario: Unrecorded call
- **WHEN** a call's cache key is not in the recordings
- **THEN** the call fails as unrecorded, naming the run, and no model is called

### Requirement: One retry for an unparsable reply
A call that fails with HTTP 400 and the error code `output_parse_failed` (the provider couldn't
parse the model's reply, which differs from one try to the next) SHALL be retried once, within
`FEEDGAP_GATEWAY_RETRIES`. A second such failure on the same call SHALL end it.

#### Scenario: An unparsable reply is retried once
- **WHEN** a call fails with HTTP 400 and the error code `output_parse_failed`, then succeeds
- **THEN** the run gets the reply, and the call records 2 attempts

#### Scenario: A second unparsable reply ends the call
- **WHEN** a call fails twice with HTTP 400 and the error code `output_parse_failed`
- **THEN** the run ends with outcome `error` after 2 attempts, naming the last error, even though
  the retry limit allows more

## MODIFIED Requirements

### Requirement: Retries with backoff
The gateway SHALL retry a call that fails with a rate limit (HTTP 429), a server error (5xx) or a
timeout, up to `FEEDGAP_GATEWAY_RETRIES` times (default 3), waiting longer each time and at least
the provider's `retry-after` when one is given. Any other error SHALL NOT be retried, except an
unparsable reply, which is retried once.

#### Scenario: Two rate limits, then a reply
- **WHEN** a call fails twice with HTTP 429 and then succeeds
- **THEN** the run gets the reply, the call records 3 attempts, and the waits grow between attempts

#### Scenario: A bad request is not retried
- **WHEN** a call fails with HTTP 400 and any error code other than `output_parse_failed`
- **THEN** the error reaches the run after 1 attempt

#### Scenario: Retries run out
- **WHEN** a call fails with HTTP 503 more times than the retry limit allows
- **THEN** the run ends with outcome `error`, naming the last error and the number of attempts
