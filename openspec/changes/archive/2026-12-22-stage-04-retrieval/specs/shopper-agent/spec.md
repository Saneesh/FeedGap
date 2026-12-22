# Spec Delta

## MODIFIED Requirements

### Requirement: Shop command
`feedgap shop <mission-id> [--feed FILE] [--max-steps N] [--prompt ID]` SHALL load the configuration,
the feed (`data/generated/feed.jsonl` by default), the mission and the prompt (`shopper/v2` by default),
print the model, prompt ID, step limit and text search method before the first model call, then print
each step and the outcome. It SHALL exit non-zero, before any model call, when the configuration, feed,
mission or prompt is invalid.

#### Scenario: Unknown mission
- **WHEN** `feedgap shop no-such-mission` runs
- **THEN** it exits non-zero, listing the known mission IDs, and makes no model call

#### Scenario: Run with a fake model
- **WHEN** the command runs with a scripted model that searches and picks
- **THEN** it prints the model, the prompt ID, the step limit, each step and the pick, and exits 0

#### Scenario: Default and earlier prompt
- **WHEN** the command runs with no `--prompt`, and again with `--prompt shopper/v1`
- **THEN** the first run records prompt `shopper/v2` and the second `shopper/v1`, and both are given
  the same five tools

#### Scenario: Unknown prompt
- **WHEN** the command runs with `--prompt shopper/v99`
- **THEN** it exits non-zero, naming `shopper/v99` and the versions that exist, and makes no model
  call

#### Scenario: Text search method printed
- **WHEN** the command runs with embeddings and the reranker off
- **THEN** the header says text search is keyword only, with no reranker, before the first model call

## ADDED Requirements

### Requirement: The shopper has five tools
Every shopper run SHALL give the model the tools `list_fields`, `search_products`, `search_text`,
`get_product` and `submit_pick`, whatever its prompt version.

#### Scenario: Tools of a run
- **WHEN** a run starts with prompt `shopper/v2`
- **THEN** the model is given exactly those five tools
