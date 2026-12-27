# model-clients Specification

## Purpose

Turns the model configured for a pipeline role into a chat model that can call tools, so agents never
name a provider or a model themselves.

## Requirements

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

### Requirement: Unsupported provider clients fail clearly
Building a client for a provider without a client in this stage SHALL fail before any request, naming
the provider, the role and the package that would add it.

#### Scenario: Anthropic not yet available
- **WHEN** the critic role resolves to an `anthropic:` model
- **THEN** building its client fails with a message naming `anthropic`, `critic` and the package needed

### Requirement: Building a client makes no request
Building a client SHALL NOT contact the provider. The key SHALL NOT appear in any message or text form
of the client that FeedGap prints.

#### Scenario: No network while building
- **WHEN** a client is built with every network connection blocked
- **THEN** it is built without error
