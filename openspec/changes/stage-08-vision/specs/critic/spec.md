# Spec Delta

## ADDED Requirements

### Requirement: What the image Critic is shown
A claim whose source is `image` SHALL be judged by the image Critic. It SHALL be shown the field with
its kind and unit, the claim's value, unit and quote, and the product's spec image itself. It SHALL
NOT be shown the transcript, the Fixer's messages, reasoning or earlier rounds, the evidence check's
result, or any answer key.

#### Scenario: The transcript stays out
- **WHEN** an image claim reaches the Critic
- **THEN** its messages hold the image and the claim, and no transcript text that isn't part of the
  claim's quote

#### Scenario: A text claim
- **WHEN** a claim's source is `description`
- **THEN** it is judged by the stage 7 Critic, with `critic/v1`, on the `critic` role's model

### Requirement: The image Critic's prompt and model
The image Critic's instructions SHALL be the prompt file `image_critic/v1`: accept the claim only if
the image itself states that value for that field. Its calls SHALL use the `vision` role's model,
record that prompt ID, and record the role `critic`.

#### Scenario: Prompt and model on the call
- **WHEN** an image Critic call is made with `FEEDGAP_MODEL_VISION` set to a vision model
- **THEN** its span and its round in the proposals file carry prompt ID `image_critic/v1` and that
  vision model

### Requirement: The image Critic's verdict
The image Critic SHALL answer with the same verdict as the stage 7 Critic: accept or reject, and a
reason of at most one sentence. A reply that doesn't give that verdict, including a reply with no
tool call, SHALL count as a reject whose reason says the verdict couldn't be read.

#### Scenario: A reply with no verdict
- **WHEN** the image Critic replies in plain text with no verdict
- **THEN** the round's verdict is reject, with a reason saying the verdict couldn't be read
