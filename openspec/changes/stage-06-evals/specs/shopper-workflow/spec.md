# Spec Delta

## ADDED Requirements

### Requirement: The workflow uses the reasoning effort
A workflow run SHALL send the run's reasoning effort with both model calls and the retry. Its record
SHALL hold the effort and max steps 3.

#### Scenario: Workflow with effort
- **WHEN** a workflow run is made with effort `low`
- **THEN** its plan and decide calls are sent with effort `low`, and its record holds effort `low`
  and max steps 3
