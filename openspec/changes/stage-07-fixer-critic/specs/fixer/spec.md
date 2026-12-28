# Spec Delta

## Purpose

Finds the value of a required field that the feed lacks, in the product's own text, and states it
as a claim with a verbatim quote, or says that the text doesn't give it.

## ADDED Requirements

### Requirement: Fix jobs from the gap scan
FeedGap SHALL make one fix job for each `missing` or `implausible` gap that the gap scan reports.
The jobs SHALL be in product ID order, then in pack field order. An `invalid_unit` gap SHALL also
make a job. A conflict SHALL NOT make a job.

#### Scenario: Jobs on the default catalog
- **WHEN** the jobs are made for the default generated catalog
- **THEN** there is one job per planted `missing_text`, `missing_image`, `missing_nowhere` and
  `wrong_unit` problem, and none for a `conflict` problem

#### Scenario: A product with no gaps
- **WHEN** a product's required fields are all present and plausible
- **THEN** it has no job

### Requirement: What the Fixer is shown
The Fixer SHALL be shown the job's field with its kind and canonical unit, and the product's ID,
category, title, bullet points and description. It SHALL NOT be shown the product's other attribute
values, the gap's detail, or any answer key.

#### Scenario: The answer key stays out
- **WHEN** a fix run is given an answer key
- **THEN** no message sent to the Fixer contains a value from it

### Requirement: The Fixer's answer
The Fixer SHALL answer each job with exactly one of:
- a claim: a number, a unit, a source (`title`, `bullets` or `description`) and a quote copied from
  that source;
- not found, with a short reason.

An answer of any other shape SHALL fail that round's evidence check.

#### Scenario: A claim
- **WHEN** the description says `W600×D650mm` and the job is the product's width
- **THEN** the Fixer may claim 600 `mm` from `description`, quoting `W600×D650mm`

#### Scenario: Not found
- **WHEN** no part of the product's text states the field
- **THEN** the expected answer is not found

### Requirement: The Fixer's prompt
The Fixer's instructions SHALL be the prompt file `fixer/v1`. Each Fixer call SHALL record that
prompt ID. The prompt SHALL tell the Fixer to answer not found rather than guess.

#### Scenario: Prompt ID on the call
- **WHEN** a Fixer call is made
- **THEN** its span and its round in the proposals file carry prompt ID `fixer/v1`

### Requirement: The Fixer's model
The Fixer SHALL use the model of the `fixer` role, which is the default model unless
`FEEDGAP_MODEL_FIXER` is set.

#### Scenario: A role override
- **WHEN** `FEEDGAP_MODEL_FIXER` names a different model from the default
- **THEN** Fixer calls use that model, and Critic calls don't
