# category-packs Specification

## Purpose

Defines, for each product category, which facts a shopper needs, in which unit, within which plausible
range, and under which labels a listing may state them, so that scanning and generation share one
source of truth.

## Requirements

### Requirement: Packs for the appliance categories
FeedGap SHALL ship a category pack for each of `washing_machine`, `refrigerator` and `dishwasher`. Each
pack lists its required fields. Each field has a name, a quantity kind, a canonical unit, a plausible
range in that unit, and one or more text labels.

#### Scenario: Load the shipped packs
- **WHEN** the packs are loaded
- **THEN** there is exactly one pack for each of the three categories, each with at least one required
  field

#### Scenario: Dimensions are required everywhere
- **WHEN** any shipped pack is inspected
- **THEN** it requires `width`, `height` and `depth`, each a length in centimetres

### Requirement: Invalid packs are rejected
Loading a pack SHALL fail, naming the pack file and every problem found, when a field has no labels,
has a minimum above its maximum, uses a unit that does not belong to its quantity kind, or repeats
another field's name.

#### Scenario: Range upside down
- **WHEN** a pack declares `width` with minimum 90 and maximum 40
- **THEN** loading fails with a message naming the pack file and the field `width`

#### Scenario: Several problems at once
- **WHEN** a pack has a duplicated field name and a field with no labels
- **THEN** one error lists both problems

### Requirement: Unit conversion within a quantity kind
FeedGap SHALL convert a value between units of the same quantity kind (for example millimetres,
centimetres and metres for length) and SHALL refuse to convert between different kinds or from an
unknown unit.

#### Scenario: Millimetres to centimetres
- **WHEN** 600 mm is converted to centimetres
- **THEN** the result is 60 cm

#### Scenario: Unknown or mismatched unit
- **WHEN** a value in `furlong`, or a value in `kg` for a length field, is converted
- **THEN** the conversion is refused, naming the unit
