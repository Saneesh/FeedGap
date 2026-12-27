# Spec Delta

## MODIFIED Requirements

### Requirement: Store format version
The store SHALL record its format version, now 3. Opening a version 1 or version 2 store SHALL
upgrade it in place to version 3, after copying the file to a backup named for its old version,
keeping every stored run, whose new fields are empty:
- from version 1: no persona, runner `agent`, no batch;
- from version 1 or 2: no reasoning effort, and no max steps.

Opening a store with a format version FeedGap doesn't know SHALL fail, naming both versions, without
changing the file.

#### Scenario: Store from a newer FeedGap
- **WHEN** the store's format version is higher than the one this FeedGap writes
- **THEN** opening it fails, naming both versions

#### Scenario: Stage 3 store upgraded
- **WHEN** a version 1 store holding two runs is opened
- **THEN** its version becomes 3, both runs load with runner `agent` and no persona, batch, effort
  or max steps, and new runs can be saved

#### Scenario: Stage 5 store upgraded
- **WHEN** a version 2 store holding a batch and its runs is opened
- **THEN** a backup `runs.sqlite.v2.bak` is written, the version becomes 3, every run and the batch
  load unchanged with no effort or max steps, and the batch can still be resumed

## ADDED Requirements

### Requirement: Effort and max steps are stored
The store SHALL save and load each run's reasoning effort and max steps.

#### Scenario: Round trip
- **WHEN** a run with effort `high` and max steps 4 is saved and loaded
- **THEN** the loaded run has effort `high` and max steps 4
