# Spec Delta

## ADDED Requirements

### Requirement: Effort and max steps as plan dimensions
A batch plan SHALL hold a list of reasoning efforts (an unset effort is written `default`) and a list
of max steps, and a cell SHALL carry one of each. Workflow cells SHALL take no max steps from the
plan. A plan saved without these lists, by an earlier FeedGap, SHALL be read with no effort and 8
steps, so its batch still resumes unchanged.

#### Scenario: A grid plan
- **WHEN** a plan has runners agent and workflow, efforts low and high, and max steps 4 and 8
- **THEN** its cells hold 4 agent setups and 2 workflow setups for each persona, mission and repeat

#### Scenario: A stage 5 batch resumes
- **WHEN** a batch saved by stage 5, with no efforts or max steps in its plan, is resumed
- **THEN** its remaining cells run with no effort and 8 steps

### Requirement: Requests and days in the dry run
The dry run SHALL estimate the batch's model requests, from the store's measured average calls per
run for each runner and max steps when it has them and from the step limit otherwise. It SHALL show
the days that number needs at `FEEDGAP_RATE_RPD` requests a day.

#### Scenario: Days on the free tier
- **WHEN** a dry run estimates 540 requests and `FEEDGAP_RATE_RPD` is 100
- **THEN** it prints the 540 requests and "about 6 days at 100 requests a day"
