# retrieval-evals Specification

## Purpose

Measures how well each search method finds the right products, against a right answer known from the
answer key, and how many of the products whose deciding fact the feed hides each method still finds.

## Requirements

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

### Requirement: Relevance from true values
A product SHALL be relevant to a query when it is in the query's category and its true values meet
every requirement. A field's true value is the answer key's true value when the key has a problem for
that product and field, and the feed's value otherwise.

#### Scenario: Width hidden in the description
- **WHEN** a dishwasher's feed width is empty, the answer key gives its true width as 44 cm, and the
  query requires width at most 45 cm
- **THEN** the dishwasher is relevant

#### Scenario: Every shipped query has an answer
- **WHEN** relevance is computed for the shipped queries on the catalog generated with the default seed
- **THEN** every query has at least one relevant product

### Requirement: Retrieval metrics
For a ranking cut at `k` results, FeedGap SHALL compute recall@k (the share of relevant products in
the top k), nDCG@k with binary relevance, and MRR (the mean of 1 / the rank of the first relevant
result, or 0 when none is in the top k), averaged over queries.

#### Scenario: Known ranking
- **WHEN** a query has relevant products A and B, k is 3, and the ranking is A, C, B
- **THEN** recall@3 is 1, the reciprocal rank is 1, and nDCG@3 is (1 + 1/log2(4)) / (1 + 1/log2(3))

#### Scenario: Nothing relevant found
- **WHEN** no relevant product is in the top k
- **THEN** recall@k, nDCG@k and the reciprocal rank are 0

### Requirement: Methods compared
The metrics SHALL be reported for each method: `filters` (the query's requirements as a structured
search of the feed as it is), `keyword`, and, with embeddings on, `embeddings` and `hybrid`; with the
reranker on, also each text method followed by `+rerank`. The report SHALL say which were not measured.

#### Scenario: Embeddings off
- **WHEN** the report runs with embeddings off
- **THEN** it has rows for `filters` and `keyword`, and says embeddings and hybrid were not measured

#### Scenario: Reranker on
- **WHEN** the report runs with embeddings off and the reranker on
- **THEN** it has rows for `filters`, `keyword` and `keyword+rerank`

### Requirement: Recall on hidden facts
For each method, FeedGap SHALL report recall@k over the relevant products that have an answer-key
problem on a field the query requires and whose feed value for that field is not the true value,
overall and for each problem kind, with the number of such products. A conflict whose feed value is
the true value (only the listing text is wrong) is not a hidden fact.

#### Scenario: Structured search misses hidden widths
- **WHEN** every relevant product of a query has its width hidden in the description
- **THEN** recall@k on hidden facts is 0 for `filters`, and is counted under problem kind
  `missing_text`

#### Scenario: Conflict with a correct feed value
- **WHEN** a relevant product has a conflict on a required field, and its feed value is the true value
- **THEN** it is not counted on hidden facts; with a wrong feed value, it is counted under `conflict`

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
