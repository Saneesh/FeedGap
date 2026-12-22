# Spec Delta

## ADDED Requirements

### Requirement: Listing text describes products in words
A product's description SHALL include one descriptive sentence for each field whose true value lies in
the bottom or top third of its pack's range and that has a phrase for that band. The sentence SHALL be
chosen the same way for the same product every time, and SHALL contain no digits.

#### Scenario: Quiet dishwasher
- **WHEN** a dishwasher's true noise is in the bottom third of the pack's noise range
- **THEN** its description has one of the dishwasher sentences for low noise

#### Scenario: Middle value
- **WHEN** a dishwasher's true noise is in the middle third of the range
- **THEN** its description has no noise sentence

### Requirement: Planted fields get no descriptive sentence
A field with a planted problem SHALL have no descriptive sentence, so the description gives no hint of
a value the feed hides.

#### Scenario: Hidden noise
- **WHEN** a quiet dishwasher has a planted problem on noise
- **THEN** its description has no noise sentence
