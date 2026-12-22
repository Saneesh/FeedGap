# run-store Specification

## Purpose

Keeps every shopper run's record in a local file after the command ends, so runs can be counted,
compared and read again later without a server.

## Requirements

### Requirement: Save and load a run
FeedGap SHALL save a run record, with its steps and tool calls, to a SQLite file
(`data/runs/runs.sqlite` by default), creating the file and folder when missing. Loading a saved run
by its ID SHALL give back a record equal to the one saved.

#### Scenario: Round trip
- **WHEN** a picked run with three steps, a cost and reasoning tokens is saved and loaded by its ID
- **THEN** the loaded record equals the saved one, including empty values, times in UTC and exact
  decimal costs

#### Scenario: Unknown run ID
- **WHEN** a run ID that was never saved is loaded
- **THEN** loading fails, naming the ID

### Requirement: Saving never replaces a run
Saving a run whose ID is already stored SHALL fail and leave the stored run unchanged.

#### Scenario: Same run saved twice
- **WHEN** the same record is saved a second time
- **THEN** the second save fails, naming the run ID, and the store still holds one copy

### Requirement: Store format version
The store SHALL record its format version. Opening a store with a format version FeedGap doesn't know
SHALL fail, naming both versions, without changing the file.

#### Scenario: Store from a newer FeedGap
- **WHEN** the store's format version is higher than the one this FeedGap writes
- **THEN** opening it fails, naming both versions
