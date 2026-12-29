# Spec Delta

## ADDED Requirements

### Requirement: Model capabilities
FeedGap SHALL ship a capabilities file that says, for each model it lists, whether the model reads
images and how many input tokens one image counts as. A model the file doesn't list SHALL be treated
as reading no images.

#### Scenario: The shipped vision model
- **WHEN** the capabilities of `groq:qwen/qwen3.8-27b` are read
- **THEN** it reads images, and one image counts as 2,048 input tokens

#### Scenario: An unlisted model
- **WHEN** the capabilities of a model the file doesn't list are read
- **THEN** it reads no images

### Requirement: A role's model must do what the role needs
Building a client for the `vision` role SHALL fail, before any request, when its model doesn't read
images. The message SHALL name the role, the model and `FEEDGAP_MODEL_VISION`, and name a model in
the capabilities file that reads images.

#### Scenario: The default model for vision
- **WHEN** the `vision` role resolves to `groq:openai/gpt-oss-20b`
- **THEN** building its client fails with a message naming `vision`, that model,
  `FEEDGAP_MODEL_VISION` and `groq:qwen/qwen3.8-27b`
