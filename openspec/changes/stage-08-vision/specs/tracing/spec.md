# Spec Delta

## ADDED Requirements

### Requirement: Images in spans by reference
A model call span SHALL record an image in its messages as the image's path, its size in bytes and
its SHA-256, never as its encoded data. An image job's trace SHALL have the transcription call as
its first LLM span, with role `vision` and prompt ID `transcriber/v1`.

#### Scenario: A transcription span
- **WHEN** an image is transcribed with tracing on
- **THEN** the call's span names the image's path and SHA-256 and holds no base64 data

#### Scenario: An image job's trace
- **WHEN** an image job ends `proposed` in round 1
- **THEN** its trace has one CHAIN span and three LLM spans: `vision` (transcription), `fixer` and
  `critic`, in that order
