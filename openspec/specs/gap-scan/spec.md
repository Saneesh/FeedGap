# gap-scan Specification

## Purpose

Finds, without any model, the required product facts that a feed leaves empty, states in an unusable
form, or contradicts. This is the cheapest signal of which products an AI shopper may be unable to
confirm.

## Requirements

### Requirement: Missing required values
The scan SHALL report a `missing` gap for each required field of the product's category pack that has
no value.

#### Scenario: Empty width
- **WHEN** a washing machine's `width` attribute is empty
- **THEN** the scan reports a `missing` gap for that product and `width`

### Requirement: Unusable units
The scan SHALL report an `invalid_unit` gap when a required field's unit is empty, unknown, or of the
wrong quantity kind.

#### Scenario: Unit of the wrong kind
- **WHEN** a refrigerator's `height` is 180 with unit `kg`
- **THEN** the scan reports an `invalid_unit` gap naming the unit

### Requirement: Implausible values
The scan SHALL convert each required value to the pack's canonical unit and SHALL report an
`implausible` gap when the result is outside the pack's plausible range, giving the value and the
range.

#### Scenario: Millimetres labelled as centimetres
- **WHEN** a dishwasher's `width` is 600 with unit `cm`
- **THEN** the scan reports an `implausible` gap with the value 600 cm and the plausible range

#### Scenario: Different unit within range
- **WHEN** a dishwasher's `width` is 600 with unit `mm`
- **THEN** no gap is reported for `width`

### Requirement: Values stated in listing text
The conflict check SHALL find values for required fields stated in the title, bullet points and
description. A value counts when it follows one of the field's labels with a number and a unit, such as
`Height 86 cm`, or appears in compact dimension form, such as `W600×D650mm`.

#### Scenario: Labelled value
- **WHEN** a bullet point reads `Height: 85 cm`
- **THEN** the check finds a `height` value of 85 cm in the bullet points

#### Scenario: Compact dimensions
- **WHEN** a description contains `W600×D650mm`
- **THEN** the check finds `width` 60 cm and `depth` 65 cm in the description

#### Scenario: Number without a label
- **WHEN** the text contains `86 cm` with no field label
- **THEN** no value is found

### Requirement: Conflicting values
The check SHALL report a conflict when, after conversion to the canonical unit, two or more sources
(title, bullet points, description, attribute) state values for the same field that differ by more than
1%. It lists each source and its value. Empty attributes are not a source.

#### Scenario: Title against bullet points
- **WHEN** the title says `Height 86 cm` and a bullet point says `Height 96 cm`
- **THEN** a conflict is reported for `height` listing the title with 86 cm and the bullet points with
  96 cm

#### Scenario: Equal values in different units
- **WHEN** the attribute is 60 cm and the description says `Width 600 mm`
- **THEN** no conflict is reported

### Requirement: Scan command
`feedgap scan <feed>` SHALL import the feed, then print the gaps and conflicts for each product and a
count of each kind. It SHALL exit 0 when the feed imports, whatever it finds, and non-zero when the feed
cannot be imported.

#### Scenario: Scan a generated feed
- **WHEN** `feedgap scan data/generated/feed.jsonl` runs
- **THEN** it lists each product with findings and prints a count of each gap kind and of conflicts

### Requirement: Comparison with an answer key
With `--answer-key <file>`, the scan SHALL also report, for each kind of finding, how many expected
findings it found, missed, and found in addition. Expected findings are derived from the answer key:
`missing_text`, `missing_image` and `missing_nowhere` give `missing` gaps, `wrong_unit` gives an
`implausible` gap, and `conflict` gives a conflict.

#### Scenario: Generated catalog matches its key
- **WHEN** a generated feed is scanned with its own answer key
- **THEN** every expected finding is found and none is found in addition
