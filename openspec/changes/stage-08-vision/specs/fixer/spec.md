# Spec Delta

## ADDED Requirements

### Requirement: Image jobs
An image job SHALL be a fix job that the text pass ended `not_found`, read from the text pass's
proposals file. A job that the text pass ended `proposed`, `rejected` or `error`, or that isn't in
that file, SHALL NOT make an image job. Image jobs SHALL keep the text pass's job order.

#### Scenario: Jobs on the default catalog
- **WHEN** the text pass on the default catalog ended 24 jobs `not_found`
- **THEN** there are 24 image jobs: the 8 `missing_image`, 8 `wrong_unit` and 8 `missing_nowhere`
  jobs

#### Scenario: A rejected text job
- **WHEN** the text pass rejected a job's claim twice
- **THEN** that job has no image job

### Requirement: What the Fixer is shown in an image job
In an image job the Fixer SHALL be shown everything a text job shows, and also the image's
transcript, marked as text a model copied from the product's spec image. It SHALL NOT be shown the
image itself.

#### Scenario: The transcript is marked
- **WHEN** the Fixer's message for an image job is built
- **THEN** it holds the transcript under a heading saying a model transcribed it from the spec image

### Requirement: The image source
In an image job the Fixer's claim MAY name `image` as its source, quoting the transcript. In a text
job, `image` SHALL fail the evidence check as an unknown source.

#### Scenario: A claim from the image
- **WHEN** the transcript has the line `Width 55.5 cm` and the job is the product's width
- **THEN** the Fixer may claim 55.5 `cm` from `image`, quoting `Width 55.5 cm`

### Requirement: The image Fixer's prompt
In an image job the Fixer's instructions SHALL be the prompt file `fixer/v2`, which adds the `image`
source to `fixer/v1` and keeps its rules: quote exactly, and answer not found rather than guess. A
text job SHALL keep `fixer/v1`. Each call SHALL record the prompt ID it used.

#### Scenario: Prompt ID on an image job's call
- **WHEN** an image job's Fixer call is made
- **THEN** its span and its round in the proposals file carry prompt ID `fixer/v2`
