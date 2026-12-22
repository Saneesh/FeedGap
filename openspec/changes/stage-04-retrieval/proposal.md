# Proposal

Learning-path stage: **Stage 4, Retrieval** (see `docs/ROADMAP.md`).

## Why

Stage 2's shopper can only filter structured attributes, one product at a time in a Python loop. A
real AI shopper also searches by words: it reads "quiet, slim dishwasher" and looks for listings that
say so. Without text search, FeedGap can't ask the question this stage exists to answer: **when a fact
is missing from the feed's fields, how many of the right products can a shopper still find, and by
which kind of search?** Answering it needs a search index, keyword and meaning-based (embedding)
search, a way to combine them, and retrieval metrics with a known right answer. Stage 5 runs hundreds
of shoppers on this index, so it has to exist, and be measured, before then.

## What Changes

- **A product index in SQLite:** every run builds an in-memory SQLite index of the feed. Structured
  attributes are stored in each category pack's unit, with any value the gap scan rejects stored as
  empty, so `search_products` becomes an SQL query with exactly the results it has today.
- **Richer synthetic listing text:** the stage 1 generator's descriptions were one template with
  almost no descriptive words (no listing said "quiet"; every one said "family"). Each product now
  gets short descriptive sentences chosen from its true values, such as "Whisper-quiet, so you can
  talk over it.", with no digits, and none for a field with a planted problem. The same seed gives
  the same values and problems; only the description text changes.
- **Keyword search:** the listing text (title, bullet points and description) is indexed with SQLite's
  full-text search (FTS5) and ranked by BM25.
- **Embedding search, optional:** with `FEEDGAP_EMBEDDINGS=on` and the `embeddings` extra installed,
  each listing is embedded by a small local model (fastembed, `BAAI/bge-small-en-v1.5`, on the CPU) and
  products are ranked by cosine similarity to the query. It is off by default, so the default setup
  still needs only a Groq key and downloads nothing.
- **Hybrid ranking:** keyword and embedding rankings are combined with reciprocal rank fusion (RRF).
  With embeddings off, text search is keyword only, and says so.
- **Reranking, optional:** with `FEEDGAP_RERANKER=on`, a small local cross-encoder
  (fastembed, `Xenova/ms-marco-MiniLM-L-6-v2`) rescores the top 20 text search results by reading the
  query and each listing together. It is off by default, and it uses the same `embeddings` extra.
- **A fifth shopper tool, `search_text`:** it ranks a category's products by how well their listing
  text matches the shopper's words. `search_products` is unchanged, so a trace shows which search the
  shopper chose.
- **Prompt `shopper/v2`:** the shopper prompt describes the new tool. It becomes the default, and
  `feedgap shop --prompt shopper/v1` runs the old prompt for comparison. Comparing them on live
  runs is proposed, and runs only when asked.
- **Retrieval metrics with a known right answer:** a shipped file of retrieval queries (the six
  missions plus about 24 more), each with structured requirements. A product is relevant when its
  **true** values (the feed corrected by the answer key) meet them. `feedgap retrieval` reports
  recall@k, nDCG@k and MRR for each search method, with and without reranking, plus recall on the
  relevant products whose deciding fact is hidden in the feed.
- **A RAG pipeline mapping:** the design and the stage doc map a standard data and RAG pipeline
  (extract, chunk, embed, vector store; query rewrite, hybrid retrieval, rerank, deduplicate, assemble
  context, generate) to FeedGap's steps, saying why chunking and a vector database are left out and
  where the agent itself rewrites queries and assembles context.

Out of scope for this stage:

- A vector database (sqlite-vec, Qdrant, pgvector) and saving embeddings or the index to disk: 60
  products are embedded in memory at the start of a run.
- LLM rerankers, and a separate query rewriting or expansion step: the shopper model already turns
  the request into filters and words.
- Hosted embedding APIs, and any embedding model other than fastembed's.
- Retrieval over images or ABO listings (stage 8 adds image reading).
- Tuning the fusion constant or weights: RRF runs with its standard constant, 60.
- Making `search_products` see facts hidden in text. Its rule that filters see only valid
  structured values is the core of FeedGap and stays.
- Running the swarm in parallel on one index (stage 5), and eval gates in CI (stage 6).

## Capabilities

### New Capabilities

- `product-index`: the in-memory SQLite index of a feed. Its structured attributes are in pack units
  for SQL filtering, and its listing text is in FTS5 for keyword search.
- `text-embeddings`: the optional local embedding model, its settings, and ranking products by cosine
  similarity.
- `hybrid-search`: combining keyword and embedding rankings with reciprocal rank fusion, and falling
  back to keyword only.
- `reranking`: the optional cross-encoder reranker, its settings, and rescoring the top results.
- `retrieval-evals`: the retrieval query file, relevance from true values, the retrieval metrics and
  `feedgap retrieval`.

### Modified Capabilities

- `synthetic-catalog`: listing descriptions gain descriptive sentences drawn from each product's true
  values, never for a field with a planted problem.
- `shopper-tools`: a new `search_text` tool. `search_products` keeps every requirement and runs on
  the index.
- `shopper-agent`: the shop command defaults to prompt `shopper/v2`, takes `--prompt`, and prints
  which text search is on before the first model call.

## Impact

- The generator (`src/feedgap/synth/draft.py`, `plant.py` and a new `phrases.py`) changes its
  description text, so a generated `data/generated/` must be regenerated with `feedgap data generate`.
- New code in `src/feedgap/retrieval/`: the index, keyword search, embeddings, fusion, queries, truth,
  metrics and report. Also changes to `shop/view.py`, `shop/tools.py`, `shop/agent_tools.py`, the shop
  command and `cli.py`, a new prompt file `prompts/shopper/v2.md`, a shipped
  `retrieval/data/queries.json`, and tests for each.
- New dependency, approved for this stage: `fastembed` (Apache-2.0; ONNX Runtime, no PyTorch), as the
  optional extra `embeddings`, and in the dev environment so type checks see it. Its default model,
  `BAAI/bge-small-en-v1.5` (MIT, about 67 MB), and the reranker model, `Xenova/ms-marco-MiniLM-L-6-v2`
  (Apache-2.0, about 80 MB), download on first use into the git-ignored `data/models/`. SQLite FTS5 is part of Python's built-in `sqlite3`.
- The tool descriptions change, so runs after this stage have a new tool fingerprint and the run
  report keeps them apart from stage 3 runs.
- Unit tests never download or run the embedding or reranker model: they use fakes. Running the real
  model locally is a manual check, which costs nothing.
