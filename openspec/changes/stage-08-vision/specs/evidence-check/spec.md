# Spec Delta

## ADDED Requirements

### Requirement: A quote from the image is in its transcript
For a claim whose source is `image`, the check SHALL pass the quote only when it appears within one
line of the job's transcript, after both are lowercased and each run of whitespace is made one
space. The other rules SHALL apply to it unchanged: the number is in the quote, the unit and range,
and the quote doesn't give the number to another field.

#### Scenario: A quote from the transcript
- **WHEN** the transcript has the line `Width 55.5 cm` and the claim quotes `width  55.5 cm` from
  `image`
- **THEN** the quote counts as found

#### Scenario: A quote across two lines
- **WHEN** the transcript has the lines `Width 55.5 cm` and `Height 83.5 cm` and the quote is
  `55.5 cm Height`
- **THEN** the check fails, saying the quote isn't in any one line of the image's transcript

#### Scenario: The image's number for another field
- **WHEN** the claim for the width quotes the transcript's line `Depth 63.5 cm`
- **THEN** the check fails, saying the quote gives 63.5 cm as the depth, not the width
