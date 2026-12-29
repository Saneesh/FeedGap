# Spec Delta

## ADDED Requirements

### Requirement: The configuration check shows image reading
The configuration check SHALL say, for the `vision` role, whether its model reads images. When it
doesn't, the check SHALL say that image fix runs will refuse to start and name
`FEEDGAP_MODEL_VISION`, and SHALL still exit successfully, since text-only work needs no vision
model.

#### Scenario: Vision on the default model
- **WHEN** `feedgap config check` runs with no `FEEDGAP_MODEL_VISION` and the default model
  `groq:openai/gpt-oss-20b`
- **THEN** the `vision` line says the model doesn't read images and names `FEEDGAP_MODEL_VISION`,
  and the command exits 0

#### Scenario: A vision model set
- **WHEN** `FEEDGAP_MODEL_VISION` is `groq:qwen/qwen3.8-27b`
- **THEN** the `vision` line says the model reads images
