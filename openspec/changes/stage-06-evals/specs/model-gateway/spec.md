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
