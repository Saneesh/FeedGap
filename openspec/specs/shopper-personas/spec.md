# shopper-personas Specification

## Purpose

Shopping styles as versioned persona files, so the same shopper can behave like different kinds of
customer, and runs can be compared by persona with nothing else changed.

## Requirements

### Requirement: Persona files
FeedGap SHALL ship persona files `careful/v1`, `hurried/v1` and `text_first/v1`, each a short
description of a shopping style. A persona file SHALL follow the prompt file rules: an ID line, and a
new version for any change. Loading an unknown persona SHALL fail, naming the personas that exist.

#### Scenario: Shipped personas load
- **WHEN** every shipped persona is loaded
- **THEN** each has its ID and a non-empty text

#### Scenario: Unknown persona
- **WHEN** persona `picky/v1` is loaded
- **THEN** loading fails, naming every persona that exists

### Requirement: Personas are found by folder
FeedGap SHALL find personas by listing the persona folders, so a persona is added by adding a folder
with its file, with no code change. No code SHALL name a persona except as a default or an example.

#### Scenario: A new persona folder needs no code
- **WHEN** a test adds a persona folder `bargain/v1.md` next to the shipped ones
- **THEN** it loads, `feedgap shop --persona bargain/v1` accepts it, the unknown-persona error names
  it, and `feedgap swarm --dry-run` plans cells for it, with no code changed

### Requirement: A persona changes only the prompt
A run with a persona SHALL send the shopper prompt followed by the persona's text as the system
message, with the same tools and step limit as a run without one. A run without a persona SHALL send
the shopper prompt alone.

#### Scenario: Same tools with and without a persona
- **WHEN** one run has persona `hurried/v1` and another has none
- **THEN** both are given the same five tools and step limit, and only the first's system message
  ends with the persona's text

### Requirement: Persona in the run record
A run SHALL record its persona ID and a fingerprint of the persona text, both empty without a
persona.

#### Scenario: Persona fingerprint follows the text
- **WHEN** two runs use persona IDs with texts that differ by one word
- **THEN** their persona fingerprints differ
