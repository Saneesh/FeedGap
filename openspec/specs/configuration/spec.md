# configuration Specification

## Purpose

Decides which model each part of the FeedGap pipeline uses and with which provider credentials, and
stops FeedGap at startup with a clear message when that configuration cannot work.

## Requirements

### Requirement: Default model is required
FeedGap SHALL require one default model reference. Startup SHALL fail with a message naming the missing
setting when no default model is configured.

#### Scenario: Default model missing
- **WHEN** FeedGap starts with no default model configured
- **THEN** startup fails and the message names the default model setting

#### Scenario: Default model present
- **WHEN** FeedGap starts with a valid default model and its provider key
- **THEN** startup succeeds

### Requirement: Model reference format
A model reference SHALL have the form `<provider>:<model-id>`, with both parts non-empty. A reference
in any other form SHALL be rejected at startup, and the message SHALL show the setting name and the
expected form.

#### Scenario: Valid reference
- **WHEN** a model reference is `groq:some-model`
- **THEN** it is accepted with provider `groq` and model ID `some-model`

#### Scenario: Missing separator or empty part
- **WHEN** a model reference is `some-model`, `groq:` or `:some-model`
- **THEN** startup fails and the message names the setting and the expected form `<provider>:<model-id>`

### Requirement: Supported providers
FeedGap SHALL accept only providers it supports. The supported providers SHALL be `groq`, `openai`,
`anthropic` and `google`. A reference to any other provider SHALL be rejected at startup with a
message listing the supported providers.

#### Scenario: Unsupported provider
- **WHEN** a model reference is `acme:some-model`
- **THEN** startup fails and the message lists the supported providers

### Requirement: Model per role with fallback to the default
FeedGap SHALL define these pipeline roles: `persona`, `fixer`, `vision`, `critic` and `guard`. Each
role SHALL use its own model when one is configured and the default model otherwise.

#### Scenario: Role without its own model
- **WHEN** only the default model is configured
- **THEN** every role resolves to the default model

#### Scenario: Role with its own model
- **WHEN** the `critic` role has its own model configured
- **THEN** `critic` resolves to that model and every other role resolves to the default model

#### Scenario: Unknown role in configuration
- **WHEN** the configuration sets a model for a role that does not exist
- **THEN** startup fails and the message lists the valid roles

### Requirement: Key required for each provider in use
For every provider used by the default model or by any role, an API key for that provider SHALL be
configured. Startup SHALL fail otherwise, and the message SHALL name each provider without a key and the
roles that use it. Providers not in use SHALL NOT need a key.

#### Scenario: Default setup with one key
- **WHEN** every role uses a `groq` model and only the Groq key is configured
- **THEN** startup succeeds

#### Scenario: Role uses a provider without a key
- **WHEN** the `critic` role uses an `anthropic` model and no Anthropic key is configured
- **THEN** startup fails and the message names `anthropic` and the role `critic`

### Requirement: Settings sources
FeedGap SHALL read settings from environment variables and from a `.env` file in the working directory.
When both set the same value, the environment variable SHALL take precedence.

#### Scenario: Environment overrides the file
- **WHEN** the `.env` file and an environment variable set different default models
- **THEN** the environment variable's model is used

### Requirement: Keys never appear in output
FeedGap SHALL NOT include the value of any API key in any output it produces, including error messages,
the configuration check, logs and the text form of its settings.

#### Scenario: Settings shown as text
- **WHEN** the loaded settings are converted to text
- **THEN** no key value appears in that text

#### Scenario: Startup error with keys configured
- **WHEN** startup fails for another reason while keys are configured
- **THEN** the error message contains no key value

### Requirement: Configuration check command
FeedGap SHALL provide a command that loads and validates the configuration and then prints, for each
role, the model it resolves to and whether that model's provider has a key. The command SHALL exit with
status 0 when the configuration is valid and a non-zero status with the validation messages otherwise.
It SHALL NOT contact any model provider.

#### Scenario: Valid configuration
- **WHEN** the check command runs with a valid configuration
- **THEN** it prints each role with its model and "key present", exits with status 0, and makes no network call

#### Scenario: Invalid configuration
- **WHEN** the check command runs and a role's provider has no key
- **THEN** it prints the validation message and exits with a non-zero status
