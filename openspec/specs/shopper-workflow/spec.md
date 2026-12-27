# shopper-workflow Specification

## Purpose

A shopper built as a fixed workflow rather than an agent: code decides the order of the steps, and
the model only plans the search and makes the pick. It runs the same missions and leaves the same
kind of record, so the two designs can be compared.

## Requirements

### Requirement: Fixed workflow steps
The workflow shopper SHALL run, in order:
- plan: one model call turns the request into filters and search words;
- search: code runs the filters, then text search with the words, keeping at most 5 products;
- read: code reads each kept product's listing;
- decide: one model call picks a product or none.

It SHALL call the same tool functions as the agent.

#### Scenario: A workflow run that picks
- **WHEN** a scripted model plans width at most 45 cm with the words "slim quiet", then picks DW-001
- **THEN** the run has 2 model calls, the searches and listing reads are recorded under the plan step,
  and the outcome is `picked` with DW-001

#### Scenario: Filters find nothing
- **WHEN** the planned filters match no product
- **THEN** the candidates come from text search alone

### Requirement: A rejected pick gets one retry
When the decide step's pick names a product that isn't a candidate or isn't in the mission's
category, the workflow SHALL send the reason back and decide once more. A second rejected pick SHALL
end the run with outcome `step_limit`.

#### Scenario: Pick of an unknown product, then a valid one
- **WHEN** the first pick names `DW-999` and the second names a candidate
- **THEN** the run has 3 model calls and ends `picked` with the candidate

### Requirement: Workflow runs are recorded like agent runs
A workflow run SHALL produce the same run record, trace, logs and store rows as an agent run, with
runner `workflow` and the prompt ID `workflow/v1`, and its model calls SHALL go through the gateway with the same caps.

#### Scenario: Runner recorded
- **WHEN** a workflow run is saved and shown with `feedgap runs show`
- **THEN** it shows runner `workflow` and each step, and `feedgap runs --by runner` counts it under
  `workflow`
