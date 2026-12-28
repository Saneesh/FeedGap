# Spec Delta

## ADDED Requirements

### Requirement: One trace per fix job
Each fix job SHALL produce one trace: a job span (kind CHAIN) carrying the product ID, field, gap
kind, merchant ID and outcome, whose children are one span per Fixer or Critic call (kind LLM), in
order. Each call span SHALL carry its role, round and prompt ID, with the attributes every model
call span carries. The job's line in the proposals file SHALL hold the trace's ID.

#### Scenario: A job proposed in round 1
- **WHEN** a job's round 1 claim passes the check and the Critic accepts it
- **THEN** its trace has one CHAIN span with outcome `proposed` and two LLM spans, roles `fixer` and
  `critic`, both round 1
