# loss-classifier Specification

## Purpose

Sorts each shopper run, and each product it passed over, by cause, using the answer key's true
values: which losses the feed caused and a fix could recover, which need the merchant to resolve a
conflict, and which are fair or genuine. Code only, no model.

## Requirements

### Requirement: Run verdict
Each run SHALL get a verdict:
- `right_pick`: it picked a relevant product;
- `wrong_pick`: it picked a product that isn't relevant;
- `missed`: it picked nothing while a relevant product existed;
- `right_no_pick`: it picked nothing and no product was relevant;
- `not_judged`: it ended `error`.

Relevance SHALL be stage 4's: the product's true values meet every requirement of the mission.

#### Scenario: Relevant pick
- **WHEN** a run on width at most 45 cm picks a dishwasher that is truly 44 cm wide
- **THEN** its verdict is `right_pick`

#### Scenario: No pick while a product fits
- **WHEN** a run ends `no_pick` and one dishwasher is relevant
- **THEN** its verdict is `missed`

### Requirement: Product loss classes
For a judged run, each relevant product other than the pick SHALL get one class: `conflict` when a
hidden required fact is of kind `conflict`; `data_loss` when it has a hidden required fact of another
kind; `fair_loss` when it is fully described and the run picked another relevant product; and
`shopper_miss` when it is fully described and the run picked no relevant product. A relevant pick is
`won`. A hidden fact is stage 4's: an answer-key problem with a wrong feed value.

#### Scenario: Width hidden in the description
- **WHEN** a run picks DW-002, and DW-004 is relevant but its feed width is empty with the width only
  in the description
- **THEN** DW-004 is a `data_loss` and DW-002 is `won`

#### Scenario: Conflict wrong in the feed
- **WHEN** a relevant product's feed width is wrong and its listing text states the true width
- **THEN** it is a `conflict`, not a `data_loss`

#### Scenario: Fully described product passed over
- **WHEN** a run picks nothing and a relevant product's required facts are all correct in the feed
- **THEN** that product is a `shopper_miss`

### Requirement: Products that don't fit
For a judged run, each product in the mission's category that isn't relevant SHALL be a
`genuine_misfit`, whether or not it was picked.

#### Scenario: A product too wide
- **WHEN** a mission requires width at most 45 cm and a dishwasher is truly 60 cm wide
- **THEN** that dishwasher is a `genuine_misfit` in every run of the mission

### Requirement: Losses report
`feedgap losses` SHALL print, for the stored runs it selects (`--batch ID`, or all), the count of each
verdict and each product class, grouped with `--by persona|runner|mission`. It SHALL then list the
products with the most `data_loss` and `conflict` classes, each with its count, its hidden fields and
problem kinds. It reads the feed and answer key (`data/generated/` by default) and calls no model.

#### Scenario: Report for a batch
- **WHEN** a batch of 4 scripted runs is stored and `feedgap losses --batch <id> --by persona` runs
- **THEN** it prints the verdicts and classes for each persona, then the products losing most to
  data loss, and exits 0

#### Scenario: No answer key
- **WHEN** the answer key file doesn't exist
- **THEN** the command exits non-zero, naming the file and `feedgap data generate`

### Requirement: Runs on another feed are left out
Each run SHALL record a fingerprint of the feed it ran on. The losses report SHALL leave out runs
whose feed fingerprint differs from the feed it reads, and say how many were left out, since their
true values could differ.

#### Scenario: Feed regenerated with another seed
- **WHEN** 3 stored runs used one feed and the report reads a feed generated with another seed
- **THEN** the report says 3 runs were left out because they ran on another feed
