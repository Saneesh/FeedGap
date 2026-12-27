# Spec Delta

## MODIFIED Requirements

### Requirement: Retrieval query file
The retrieval queries SHALL be the missions: each mission is one query, with its request as the
query text and its requirements as the query's requirements. Loading SHALL fail, naming every problem,
for a duplicate ID, an unknown category or a requirement the category's pack rejects.

#### Scenario: Shipped file
- **WHEN** the retrieval queries are loaded from the shipped missions file
- **THEN** there are 30 queries, one for each mission, with the mission's request as its text

#### Scenario: Invalid query
- **WHEN** a missions file has a duplicate ID and a mission whose requirement uses `kg` for width
- **THEN** loading fails, naming both problems

### Requirement: Retrieval report command
`feedgap retrieval [--feed FILE] [--answer-key FILE] [--missions FILE] [--k N]` SHALL print the
metrics table and the hidden-fact recall, calling no chat model. It SHALL default to
`data/generated/feed.jsonl`, `data/generated/answer_key.json`, the shipped missions file and k = 10,
and SHALL exit non-zero, naming the file, when a file is missing or invalid.

#### Scenario: Report on the generated catalog
- **WHEN** `feedgap retrieval` runs on a generated catalog with embeddings off
- **THEN** it prints the query count, k, recall@k, nDCG@k and MRR for `filters` and `keyword`, and the
  hidden-fact recall by problem kind, and exits 0

#### Scenario: No answer key
- **WHEN** the answer key file doesn't exist
- **THEN** the command exits non-zero, naming the file and `feedgap data generate`

#### Scenario: Same numbers as before the merge
- **WHEN** `feedgap retrieval` runs on the default catalog after the missions and queries are merged
- **THEN** every metric equals the stage 4 result for the same 30 queries
