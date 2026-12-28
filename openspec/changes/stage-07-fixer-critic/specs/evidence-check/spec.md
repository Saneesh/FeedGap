# Spec Delta

## Purpose

Checks, in code and with no model, that a Fixer's claim is backed by the listing it quotes and fits
the field, so only claims with real evidence reach the Critic.

## ADDED Requirements

### Requirement: The quote is in its source
The check SHALL pass a claim's quote only when it appears in the named source of the product, after
both are lowercased and each run of whitespace is made one space. For `bullets`, the quote SHALL
appear within one bullet point.

#### Scenario: A quote that isn't there
- **WHEN** the Fixer quotes `Width: 60 cm` and the description doesn't contain it
- **THEN** the check fails, saying the quote isn't in the description

#### Scenario: Spacing and case
- **WHEN** the description has `w600 ×  d650mm` and the quote is `W600 × D650mm`
- **THEN** the quote counts as found

### Requirement: The number is in the quote
The check SHALL pass a claim only when the claimed number appears in the quote as a number. Writing
`600` as `600.0` counts. `60` inside `600` does not.

#### Scenario: A number the quote doesn't state
- **WHEN** the claim is 60 `cm` and the quote is `W600×D650mm`
- **THEN** the check fails, saying the quote doesn't state 60

### Requirement: Unit and range
The check SHALL pass a claim only when its unit is of the field's kind and the value, converted to
the pack's canonical unit, is inside the field's plausible range.

#### Scenario: Wrong kind of unit
- **WHEN** the job is width and the claim's unit is `kg`
- **THEN** the check fails, saying `kg` isn't a length

#### Scenario: Outside the range
- **WHEN** the claim converts to a width outside the pack's range
- **THEN** the check fails, naming the range

### Requirement: The quote doesn't give the number to another field
When the quote labels the claimed number as a different field of the pack, such as `Height: 85 cm`
for a width job, the check SHALL fail, naming that field.

#### Scenario: Another field's value
- **WHEN** the job is width and the quote is `Height: 85 cm`
- **THEN** the check fails, saying the quote gives 85 cm as the height

### Requirement: The check's result
The check SHALL return pass, or fail with every reason that applies, in the order above. A not found
answer SHALL pass with nothing to check. The same claim and product SHALL always give the same
result.

#### Scenario: Several reasons
- **WHEN** a claim's quote isn't in the source and its unit is the wrong kind
- **THEN** the result fails with both reasons, the quote first
