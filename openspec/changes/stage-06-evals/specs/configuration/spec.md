# Spec Delta

## ADDED Requirements

### Requirement: Reasoning effort setting
`FEEDGAP_REASONING_EFFORT` SHALL accept `low`, `medium` or `high`, and be unset by default, which
sends no effort and leaves the provider's default. Any other value SHALL fail the settings check,
listing the allowed values.

#### Scenario: Unset
- **WHEN** `FEEDGAP_REASONING_EFFORT` is not set
- **THEN** `feedgap config check` shows the reasoning effort as "provider default"

#### Scenario: Invalid value
- **WHEN** `FEEDGAP_REASONING_EFFORT` is `max`
- **THEN** the settings check fails, naming `low`, `medium` and `high`

### Requirement: Daily request limit for estimates
`FEEDGAP_RATE_RPD` SHALL hold the provider's daily request limit, 100 by default, a whole number of
at least 1. It SHALL be used only to estimate how many days a batch needs, never to limit calls.

#### Scenario: Default
- **WHEN** `FEEDGAP_RATE_RPD` is not set
- **THEN** `feedgap config check` shows 100 requests a day, "for estimates only"
