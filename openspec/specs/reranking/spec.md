# reranking Specification

## Purpose

Rescores the top text search results with a cross-encoder, which reads the query and each listing
together, so the best match rises to the top. It is optional and off by default, and its effect is
measured, not assumed.

## Requirements

### Requirement: Reranker is off by default
FeedGap SHALL use no reranker unless `FEEDGAP_RERANKER` is `on`. The setting SHALL accept only `on`
and `off`, read from the environment or `.env`, and any other value SHALL fail before any model call,
naming the setting and the allowed values. The reranker SHALL NOT depend on embeddings being on.

#### Scenario: No setting
- **WHEN** FeedGap starts with no `FEEDGAP_RERANKER` setting
- **THEN** the reranker is off and no reranker model is loaded or downloaded

#### Scenario: Invalid value
- **WHEN** `FEEDGAP_RERANKER` is `maybe`
- **THEN** the command fails before any model call, naming `FEEDGAP_RERANKER`, `on` and `off`

### Requirement: Reranker model setting
With the reranker on, FeedGap SHALL use the model named by `FEEDGAP_RERANKER_MODEL` (default
`Xenova/ms-marco-MiniLM-L-6-v2`), keeping its files in the embedding cache folder.

#### Scenario: Default model
- **WHEN** the reranker is on and no model is given
- **THEN** the model is `Xenova/ms-marco-MiniLM-L-6-v2`, kept in `data/models`

### Requirement: Missing reranker package is explained
When the reranker is on but its package is not installed, the command SHALL fail before any model
call with a message naming `FEEDGAP_RERANKER` and `uv sync --extra embeddings`.

#### Scenario: Extra not installed
- **WHEN** `FEEDGAP_RERANKER` is `on` and the package can't be imported
- **THEN** the command fails, naming `FEEDGAP_RERANKER` and `uv sync --extra embeddings`

### Requirement: Rerank the top results
With the reranker on, text search SHALL score the query against the listing text of its top 20 results
and reorder those 20 by score, highest first, with ties broken by product ID. Results after the 20th
SHALL keep their order, below the reranked ones.

#### Scenario: Reranker reverses the order
- **WHEN** keyword search ranks A, B, C and the reranker scores C highest, then A, then B
- **THEN** the ranking is C, A, B

#### Scenario: Only the top 20 are rescored
- **WHEN** a ranking has 25 products
- **THEN** only the first 20 are scored, and products 21 to 25 follow them in their original order
