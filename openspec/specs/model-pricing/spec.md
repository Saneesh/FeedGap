# model-pricing Specification

## Purpose

Gives every model call a cost in US dollars, from a price file kept in the repository, so runs can be
compared by what they would cost at list price even on a free tier.

## Requirements

### Requirement: Versioned price file
FeedGap SHALL ship a price file with a version, the date the prices were checked, the source, and for
each model (written `<provider>:<model-id>`) its price in US dollars per million input, cached input
and output tokens. Loading SHALL fail, listing every problem, for a negative price, a missing input or
output price, or a model written in the wrong form.

#### Scenario: Shipped price file loads
- **WHEN** the shipped price file is loaded
- **THEN** it has a version, a checked date, a source and at least one `groq:` model

#### Scenario: Invalid price file
- **WHEN** a price file has a negative output price for one model and no input price for another
- **THEN** loading fails, naming both models and both problems

### Requirement: Cost of a model call
The cost of a model call SHALL be: uncached input tokens (input minus cache-read) at the input price,
cache-read tokens at the cached input price (the input price when none is listed), and output tokens,
which include reasoning tokens, at the output price. The cost SHALL be computed in decimal, not
floating point.

#### Scenario: Call with cache reads
- **WHEN** a call has 1,200 input tokens of which 1,000 were cache reads, and 60 output tokens, at
  $0.50 input, $0.25 cached input and $2.00 output per million
- **THEN** its cost is $0.000470 (200 × 0.50 + 1,000 × 0.25 + 60 × 2.00, per million)

#### Scenario: No cached price listed
- **WHEN** the model has no cached input price
- **THEN** cache-read tokens are charged at the input price

### Requirement: Unknown cost stays empty
A model call's cost SHALL be empty, never zero or estimated, when its model has no price in the file
or the provider didn't report its input or output tokens.

#### Scenario: Model not in the price file
- **WHEN** a run uses a model the price file doesn't list
- **THEN** every step's cost is empty, and the run still completes

### Requirement: Prices for the trace viewer
`feedgap prices` SHALL print the price file's version and checked date, and for each model the name
pattern, provider and prices per million tokens to enter in Phoenix's model settings, so Phoenix shows
the same cost as FeedGap. It calls no model and opens no connection.

#### Scenario: List the prices
- **WHEN** `feedgap prices` runs
- **THEN** it prints one line per model in the price file, with a name pattern that matches only that
  model's ID exactly, its provider, and its input, cached input and output prices
