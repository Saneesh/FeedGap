# Spec Delta

## ADDED Requirements

### Requirement: Grouping and filters by effort and max steps
`feedgap runs` SHALL accept `--by effort` and `--by max_steps`, and filters `--effort` and
`--max-steps`. A run with no effort SHALL show as `default`, and a run with no max steps as
`unknown`.

#### Scenario: Group by effort
- **WHEN** `feedgap runs --batch ID --by effort` runs over a batch with efforts low and high
- **THEN** it prints one group for `effort=low` and one for `effort=high`, each with its runs, cost
  and calls
