# Spec Delta

## MODIFIED Requirements

### Requirement: Store format version
The store SHALL record its format version, now 2. Opening a version 1 store SHALL upgrade it in place
to version 2, keeping every stored run, whose new fields are empty (no persona, runner `agent`, no
batch). Opening a store with a format version FeedGap doesn't know SHALL fail, naming both versions,
without changing the file.

#### Scenario: Store from a newer FeedGap
- **WHEN** the store's format version is higher than the one this FeedGap writes
- **THEN** opening it fails, naming both versions

#### Scenario: Stage 3 store upgraded
- **WHEN** a version 1 store holding two runs is opened
- **THEN** its version becomes 2, both runs load with runner `agent` and no persona or batch, and new
  runs can be saved

## ADDED Requirements

### Requirement: New run fields are stored
Saving and loading a run SHALL keep its persona ID and fingerprint, runner, batch ID, repeat number,
merchant ID and feed fingerprint, and for each step its number of attempts, its rate-limit wait and
whether it came from the cache.

#### Scenario: Round trip of a batch run
- **WHEN** a workflow run with persona `careful/v1`, batch `B1`, repeat 2 and merchant `demo` is saved
  and loaded
- **THEN** the loaded record equals the saved one

### Requirement: Batches are stored
The store SHALL save a batch's ID, start time, plan, caps, status and cost, update its status and
cost as it runs, and list a batch's saved runs by cell.

#### Scenario: Batch status changes
- **WHEN** a batch is saved as `running` and later marked `budget`
- **THEN** loading it gives status `budget` and the plan it was saved with
