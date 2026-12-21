# prompt-files Specification

## Purpose

Keeps every prompt in a file with a version ID, so a run can record exactly which instructions the
model was given and a prompt change is a visible, reviewable change.

## Requirements

### Requirement: Prompts load by ID
FeedGap SHALL load a prompt by an ID of the form `<name>/v<number>`, such as `shopper/v1`, from a file
shipped with the package, and SHALL return its ID and text.

#### Scenario: Shopper prompt
- **WHEN** prompt `shopper/v1` is loaded
- **THEN** its ID is `shopper/v1` and its text is not empty

#### Scenario: Unknown prompt
- **WHEN** prompt `shopper/v99` is loaded
- **THEN** loading fails, naming `shopper/v99` and the versions that exist for `shopper`

### Requirement: A prompt file declares its own ID
Each prompt file SHALL state its ID on its first line, and loading SHALL fail when that ID does not
match the file it was loaded from.

#### Scenario: ID mismatch
- **WHEN** the file for `shopper/v2` declares `shopper/v1`
- **THEN** loading fails, naming both IDs
