# Spec Delta

## ADDED Requirements

### Requirement: Shop with a reasoning effort
`feedgap shop --effort low|medium|high` SHALL run with that reasoning effort in place of
`FEEDGAP_REASONING_EFFORT`. The run header SHALL show the effort, or "provider default".

#### Scenario: Effort on the command line
- **WHEN** `feedgap shop MISSION --effort low` runs
- **THEN** every model call of the run is sent with effort `low`, and the header shows it

### Requirement: Effort and max steps in the record
The run record SHALL hold the run's reasoning effort (empty when unset) and its max steps, and the
run span SHALL carry both.

#### Scenario: Recorded setup
- **WHEN** an agent run is made with effort `medium` and `--max-steps 4`
- **THEN** its record and run span hold effort `medium` and max steps 4
