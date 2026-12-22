# Spec Delta

## MODIFIED Requirements

### Requirement: Client for a role
FeedGap SHALL build a tool-calling chat model for a role from that role's configured model and its
provider's key. It SHALL use temperature 0, a request timeout, no client retries of its own (the
gateway retries), and a maximum output length per call.

#### Scenario: Persona role on Groq
- **WHEN** the persona role resolves to `groq:some-model` and a Groq key is set
- **THEN** the client uses model `some-model` with that key

#### Scenario: Role with its own model
- **WHEN** the critic role has its own Groq model and the persona role uses the default
- **THEN** the persona client and the critic client use different models

#### Scenario: Retries are left to the gateway
- **WHEN** a client is built for the persona role
- **THEN** it is set to make no retries of its own
