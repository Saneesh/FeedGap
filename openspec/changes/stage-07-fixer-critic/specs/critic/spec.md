# Spec Delta

## Purpose

Gives each claim that passed the evidence check an independent second reading: a separate model
call that decides whether the quote really states that value for that field.

## ADDED Requirements

### Requirement: What the Critic is shown
The Critic SHALL be shown the field with its kind and unit, the claim's value, unit, source and
quote, and the product's title, bullet points and description. It SHALL NOT be shown the Fixer's
messages, reasoning or earlier rounds, the evidence check's result, or any answer key.

#### Scenario: No Fixer reasoning
- **WHEN** the Fixer's reply includes reasoning text before its answer
- **THEN** no message sent to the Critic contains that text

### Requirement: Only checked claims reach the Critic
The Critic SHALL be called only for a claim that passed the evidence check. A not found answer and a
claim that failed the check SHALL NOT be sent to the Critic.

#### Scenario: A failed check
- **WHEN** a claim fails the evidence check
- **THEN** no Critic call is made in that round

### Requirement: The Critic's verdict
The Critic SHALL answer with accept or reject and a reason of at most one sentence. An answer of any
other shape SHALL count as a reject whose reason says the verdict couldn't be read.

#### Scenario: A reject
- **WHEN** the Critic finds the quote gives the depth, not the width
- **THEN** its verdict is reject, with a reason saying so

### Requirement: The Critic's prompt and model
The Critic's instructions SHALL be the prompt file `critic/v1`, and each Critic call SHALL record
that prompt ID. The Critic SHALL use the model of the `critic` role, which is the default model
unless `FEEDGAP_MODEL_CRITIC` is set.

#### Scenario: Prompt ID on the call
- **WHEN** a Critic call is made
- **THEN** its span and its round in the proposals file carry prompt ID `critic/v1`
