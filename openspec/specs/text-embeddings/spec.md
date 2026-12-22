# text-embeddings Specification

## Purpose

Ranks products by meaning rather than shared words, using a small embedding model that runs locally,
so a query like "quiet" can find a listing that says "whisper-silent". It is optional and off by
default.

## Requirements

### Requirement: Embeddings are off by default
FeedGap SHALL use no embedding model unless `FEEDGAP_EMBEDDINGS` is `on`. The setting SHALL accept only
`on` and `off`, read from the environment or `.env`, and any other value SHALL fail before any model
call, naming the setting and the allowed values.

#### Scenario: No setting
- **WHEN** FeedGap starts with no `FEEDGAP_EMBEDDINGS` setting
- **THEN** embeddings are off and no embedding model is loaded or downloaded

#### Scenario: Invalid value
- **WHEN** `FEEDGAP_EMBEDDINGS` is `maybe`
- **THEN** the command fails before any model call, naming `FEEDGAP_EMBEDDINGS`, `on` and `off`

### Requirement: Embedding model and cache settings
With embeddings on, FeedGap SHALL use the model named by `FEEDGAP_EMBEDDING_MODEL` (default
`BAAI/bge-small-en-v1.5`) and SHALL keep downloaded model files in the folder named by
`FEEDGAP_EMBEDDING_CACHE` (default `data/models`), so a model downloads once.

#### Scenario: Default model and cache
- **WHEN** embeddings are on and neither setting is given
- **THEN** the model is `BAAI/bge-small-en-v1.5` and its files are kept in `data/models`

### Requirement: Missing embedding package is explained
When embeddings are on but the embedding package is not installed, the command SHALL fail before any
model call with a message naming `FEEDGAP_EMBEDDINGS` and the command that installs the `embeddings`
extra.

#### Scenario: Extra not installed
- **WHEN** `FEEDGAP_EMBEDDINGS` is `on` and the embedding package can't be imported
- **THEN** the command fails, naming `FEEDGAP_EMBEDDINGS` and `uv sync --extra embeddings`

### Requirement: Rank products by similarity
With embeddings on, FeedGap SHALL embed each product's listing text (title, bullet points and
description) once per run, and SHALL rank a category's products by the cosine similarity of their
embedding to the query's, most similar first, with ties broken by product ID.

#### Scenario: Most similar first
- **WHEN** a query's embedding is closest to product `DW-004`'s and next closest to `DW-001`'s
- **THEN** the ranking starts `DW-004`, `DW-001`

#### Scenario: Listings embedded once
- **WHEN** three queries are ranked in one run
- **THEN** each listing's text was embedded once, and each query once
