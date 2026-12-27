# Spec Delta

## ADDED Requirements

### Requirement: Reasoning effort is sent to the model
When a reasoning effort is set, the model client SHALL send it with every call of the role. When it
is unset, the client SHALL send none.

#### Scenario: Effort set
- **WHEN** the effort is `low` and the model is `groq:openai/gpt-oss-20b`
- **THEN** each call's request has reasoning effort `low`

#### Scenario: Effort unset
- **WHEN** no effort is set
- **THEN** each call's request has no reasoning effort field

### Requirement: Only models that accept an effort get one
A model-capabilities file SHALL list the reasoning efforts each model accepts. Setting an effort for
a model that the file doesn't list as accepting it SHALL fail before any call, naming the model and
the efforts it accepts, if any.

#### Scenario: A model without efforts
- **WHEN** the effort is `low` and the model isn't listed as accepting efforts
- **THEN** building the client fails, saying the model accepts no reasoning effort, and no call is
  made
