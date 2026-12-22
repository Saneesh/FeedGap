# Design

## Context

- `search_products` (`src/feedgap/shop/tools.py`) loops over a `FeedView` in Python. For each product it
  runs the gap scan, converts each attribute to the pack's unit and compares it. The products are sorted
  by ID. The behaviour is pinned by the `shopper-tools` spec and its tests, and it is the rule FeedGap
  depends on: a value the gap scan rejects never matches.
- The feed is 60 products from `data/generated/feed.jsonl`. The answer key (`answer_key.json`) lists
  every planted problem, with the field, the true value and the kind (`missing_text`, `missing_image`,
  `missing_nowhere`, `wrong_unit`, `conflict`).
- Six missions carry structured requirements (`Filter`: field, `max`/`min`/`equals`, value, unit).
- Constraints: 8 GB RAM, no local LLMs, the default setup needs only a Groq key, pyright is strict for
  `src/`, and unit tests never call a model or open a network connection.
- Python's built-in `sqlite3` here is SQLite 3.53.1 with FTS5 compiled in.
- fastembed 0.10.0 (Apache-2.0) supports Python 3.13 and runs ONNX models with no PyTorch.
  `TextEmbedding(model_name=..., cache_dir=...)` and `.embed(texts)` yield one float32 array per text,
  and the default model `BAAI/bge-small-en-v1.5` has 384 dimensions and is about 67 MB.

## Goals / Non-Goals

**Goals:**

- One index per run that serves structured filters (SQL) and text search (FTS5 and, optionally,
  embeddings and a reranker), with `search_products` results byte-for-byte unchanged.
- Retrieval numbers with a known right answer, broken down by the kind of hidden fact, so later stages
  can see whether text search hides or reveals FeedGap's problem.
- Each retrieval idea is small enough to read in one sitting: index, keyword, embeddings, fusion,
  reranking, metrics.

**Non-Goals:**

- Search speed. With 60 products, any of these methods answers in milliseconds, so no benchmarks or
  index tuning.
- Making text search match numbers or units. "W450×D600mm" splits into the tokens `w450` and `d600mm`.
  Comparing quantities is what filters are for, and that limit is reported, not worked around.
- Thread safety of the index across parallel shoppers. Stage 5 decides how the swarm shares or copies
  it.

## Decisions

### 1. SQLite in memory as the index

Every `FeedView.of(...)` builds an in-memory SQLite database (`sqlite3.connect(":memory:")`) with three
tables:

- `products` (ID, category and title);
- `attribute_values` (product, field, and the value in the pack's unit, or NULL);
- `listing_text`, an FTS5 virtual table over title, bullets and description, with product ID and
  category as unindexed columns.

`search_products` becomes one `SELECT` with one `EXISTS` condition per filter, ordered by product ID.

**Why the problem needs it:** an AI shopper on a real platform queries a search service, not a Python
loop. One engine for both filters and text keeps the two kinds of search over the same data, so a
difference in what they find comes from the method, not from two copies of the feed.

Alternatives considered:

- **Keep the Python loop and add a separate text index:** this gives two sources of truth for the same
  products.
- **SQLite on disk:** it would need cache rules so it never goes stale against the feed, and 60
  products rebuild in milliseconds.
- **DuckDB, or Elasticsearch or OpenSearch:** each is a new dependency or a server. The production
  mapping below names the production stand-in instead.

The index is built in `FeedView.of`, so every existing caller, and every `shopper-tools` test, keeps
working unchanged. That unchanged test suite is the proof that the SQL rewrite preserves behaviour.

### 2. Values normalised once, rejections stored as NULL

At build time each attribute goes through the same gap scan and unit conversion as today (`Decimal`).
The result is stored as a SQLite REAL in the pack's unit, or NULL when the scan rejects it, or when it
is empty or its unit is unusable. In SQL, `NULL <= 45` is not true, so a rejected value can never
match. That keeps the stage 2 rule by construction, not by an extra check.

Filter targets are converted from `Decimal` to `float` the same way, so equal decimals give equal
floats, and the conversion keeps order for values of realistic precision. An equivalence test applies
every mission's requirements and a grid of single filters (each field, each operator, at the pack's
min, middle and max) to the default catalog. It compares the results with the stage 2 search, which
is kept as a reference in the test helpers.

Alternatives considered:

- **Storing decimals as text and comparing in Python:** this loses the point of SQL filters.
- **Scaled integers:** they are exact, but every unit then needs a scale. REAL is enough, and the
  equivalence test checks it.

### 3. FTS5 with stemming, BM25, and a word-only query

`listing_text` uses `tokenize = 'porter unicode61'`:

- `unicode61` splits on punctuation and ignores case;
- `porter` reduces words to stems, so `settings` matches `setting`.

Ranking uses FTS5's built-in `bm25()`, with equal column weights.

The shopper's query is never passed to `MATCH` as written: FTS5 query syntax (`AND`, `"`, `*`,
parentheses) would turn a stray character into an error, or into a different query. Instead the query
is split into words (`\w+`), each word is double-quoted, and the words are joined with `OR`. BM25 then
rewards listings that contain more, and rarer, query words. A query with no words is rejected.

**Why the problem needs it:** keyword search is what most product search still runs on. It shows
plainly which words a listing has and which it doesn't, and it is the baseline any embedding search
has to beat.

Alternatives considered:

- **`LIKE '%word%'`:** it has no ranking and no stemming.
- **The `rank-bm25` package:** it adds a dependency for what FTS5 already does.
- **Joining the words with AND:** one missing word would hide a good listing, and shopper queries are
  short and loose.

### 4. fastembed as an optional local embedder, behind a small interface

The user chose this. An `Embedder` `Protocol` has two methods, one embedding listing texts and one
embedding a query, each returning plain `tuple[float, ...]` vectors:

- `FastEmbedder` implements it in one module, importing `fastembed` inside its constructor. If the
  import fails, that becomes the error named in the `text-embeddings` spec.
- Tests use `FakeEmbedder`, which maps known texts to fixed vectors.
- Vectors are normalised by FeedGap, because the docs don't promise normalised output.
- Cosine similarity is computed in plain Python: 60 × 384 multiplications per query take a fraction
  of a millisecond. That keeps numpy, and its types, out of `src/` outside the adapter.

Checked at task 3.1 against the installed fastembed 0.10.0:

- `TextEmbedding(model_name, cache_dir, ...)` has `embed`, `query_embed` and `passage_embed`, and each
  yields one numpy array per text.
- For `bge-small-en-v1.5`, `query_embed` and `passage_embed` add no prefix: the base class just calls
  `embed`, and only some models, such as the multitask ones, override them.

The adapter still calls `passage_embed` for listings and `query_embed` for queries, so a model that
treats them differently gets that treatment. It adds no prefix itself, because BGE v1.5 was trained
to retrieve without its query instruction.

Listings are embedded once, when the run's index is built with embeddings on. That's about 60 short
texts, a second or two on the M1. Queries are embedded when searched.

**Why the problem needs it:** customers describe needs in their own words ("whisper-quiet", "for a
small flat"), and listings use different words. Keyword search can't connect them and embeddings can.
Measuring whether that helps on this catalog is part of the stage's answer.

Packaging:

- The `embeddings` extra is added with `uv add --optional embeddings fastembed`.
- The dev group gets `feedgap[embeddings]`, so `uv run pyright` and `uv run pytest` always see the
  package; if uv refuses a self-reference, `fastembed` itself goes in the dev group.
- The settings `FEEDGAP_EMBEDDINGS`, `FEEDGAP_EMBEDDING_MODEL` and `FEEDGAP_EMBEDDING_CACHE` follow the
  stage 3 telemetry settings pattern (pydantic-settings, environment and `.env`).
- `data/models/` is git-ignored.

Alternatives considered:

- **sentence-transformers:** it pulls in PyTorch, gigabytes on an 8 GB machine.
- **A hosted embedding API:** it needs a second paid key, and Groq offers none.
- **Leaving embeddings out:** that is allowed by the ROADMAP's cut list, but it leaves hybrid search
  with nothing to combine.

### 5. Reciprocal rank fusion with k = 60

`hybrid = rrf([keyword_ranking, embedding_ranking])`:

- each product scores Σ 1 / (60 + rank) over the rankings it appears in;
- ties go to the product ID.

The keyword ranking holds only products that share a word with the query. The embedding ranking holds
every product in scope, so a product with no shared word can still rank.

**Why the problem needs it:** BM25 scores (unbounded) and cosine similarity (from −1 to 1) aren't on
one scale, so adding them needs a normalisation that changes with every query. RRF uses only ranks, so
it needs no tuning. That's why it is the default hybrid method in Elasticsearch, OpenSearch and Azure
AI Search.

Alternatives considered:

- **A weighted score sum with min-max normalisation:** it has a weight to tune and a scale that
  shifts with each query.
- **Keyword retrieval, then reranking by embeddings:** it can never surface a product with no shared
  word.

### 6. Optional cross-encoder reranking of the top 20

The user asked for this. A `Reranker` `Protocol` scores a query against several texts:

- `FastReranker` implements it with fastembed's `TextCrossEncoder` (from `fastembed.rerank.cross_encoder`),
  calling `rerank(query, documents)`, which yields one score per document in input order. That's the
  documented API; task 5.1 re-checks it against the installed version.
- Tests use `FakeReranker`, with fixed scores.

With `FEEDGAP_RERANKER=on`, text search, keyword or hybrid, takes its top 20 results, scores each
listing's text against the query, and reorders those 20 by score (ties by ID). The rest follow
unchanged. The method gains `+rerank`.

The default model is `Xenova/ms-marco-MiniLM-L-6-v2`: Apache-2.0, about 80 MB, the smallest in
fastembed's reranker list. It uses the same `embeddings` extra and cache folder, so it adds no new
dependency.

**Why the problem needs it:** BM25 and embeddings each score a listing without reading it next to the
query. An embedding squeezes the whole listing into one vector, computed before the query is known. A
cross-encoder reads the query and the listing together, which is more accurate but too slow to run on
a whole catalog. Retrieve broadly, then rerank a few: that's the standard two-stage design. Here,
`feedgap retrieval` shows whether it actually helps on product listings, since the model was trained
on web search passages.

Alternatives considered:

- **An LLM as reranker:** it costs a paid call for every search, and its scores are hard to
  reproduce.
- **`BAAI/bge-reranker-base`:** about 1 GB, too much for a learning default on 8 GB.
- **`jina-reranker-v2`:** its CC-BY-NC licence rules it out.
- **Reranking the whole category:** that removes the reason for two stages, and 20 is the usual
  "retrieve many, rerank few" cut.

### 7. A separate `search_text` tool

The user chose this. `search_products` keeps its schema and description, and `search_text(query,
category?, limit=10)` is a fifth tool. The tool returns the method (`keyword` or `hybrid`) and the
ranked products (ID, category, title), without scores: scores mean nothing to the model and invite
false precision.

**Why:** a trace then shows which search the shopper chose and when, which is a question about agent
behaviour worth asking in stage 5.

Alternatives considered:

- **An optional `query` argument on `search_products`:** one tool, but the choice becomes invisible.
- **Not exposing text search to the shopper yet:** the stage then can't show agent behaviour.

### 8. Prompt `shopper/v2` as the default, same tools for every prompt

`shopper/v2` is `shopper/v1` plus:

- the description of `search_text`;
- one instruction: when filters find few or no products, search the listing text with words from the
  request, then read those listings to confirm each requirement.

`SHOPPER_PROMPT_ID` becomes `shopper/v2`, and `feedgap shop --prompt` loads any version through the
existing loader, whose error already names the versions that exist.

Both prompt versions get all five tools, so a v1 versus v2 comparison changes one thing, the prompt,
and shares one tool fingerprint. Stage 3 runs have a different tool fingerprint and stay apart in
`feedgap runs`.

Per CLAUDE.md, a changed prompt means proposing an eval run. Here that's a live run of the six
missions under both prompts, which happens only when asked, with model and budget stated first.

Alternatives considered:

- **Editing v1 in place:** forbidden, because a prompt ID must always mean one text.
- **Binding only four tools for v1:** v1 would then differ in two ways at once.

### 9. Ground truth from true values, and recall on hidden facts

The user chose this.

- `true_value(product, field)` is the answer key's true value (with its unit) when the key has a
  problem for that product and field, and the feed's attribute otherwise.
- A product is relevant when it is in the query's category and its true values meet every requirement,
  checked with the same `Filter` comparison as missions.
- Relevance is binary, so nDCG is the binary form.

The report's **hidden** subset is the relevant products with an answer-key problem on a required
field whose feed value isn't the true value, grouped by problem kind. A conflict where the feed is
right and only the listing text is wrong hides nothing from a filter, so it isn't counted: the first
run counted all 9 such conflicts as `filters` successes, which made structured search look like it
recovered hidden facts. The user chose to leave them out. It's the number this stage exists for:

- `filters` should score 0 on hidden facts, by FeedGap's own rule;
- `keyword` can recover `missing_text` but never `missing_image` (until stage 8);
- `missing_nowhere` is the ceiling no search can reach.

The `filters` method uses the query's requirements exactly, the best a shopper could ask for, ordered
by product ID like `search_products`. Its MRR and nDCG therefore reflect ID order, which the stage doc
points out.

The query file `src/feedgap/retrieval/data/queries.json` has the same shape as missions plus `text`:

- the six missions, with `text` set to their request;
- 24 more queries, 8 per category, written in customer words before any retrieval result is seen.

The stage doc states that rule, which stops the queries from being tuned to the template text. A test checks that every shipped query has at least one relevant
product in the default catalog.

Alternatives considered:

- **Relevance from the feed as is:** it would call hidden-fact products irrelevant and hide the
  problem.
- **Hand-labelled relevance:** it is slow and untestable, while the answer key already holds the truth.
- **Graded relevance:** the requirements are pass or fail, so grades would be invented.

### 10. Production mapping

Each piece of this stage stands in for a production component:

| FeedGap now | Production stand-in |
|---|---|
| SQLite `attribute_values` and SQL filters | Structured filters in Elasticsearch, OpenSearch or Postgres |
| SQLite FTS5 with BM25 | Elasticsearch or OpenSearch BM25 |
| In-memory vectors with fastembed | A vector index (pgvector, Qdrant, OpenSearch k-NN) and an embedding service |
| RRF in Python | The hybrid query (RRF) built into OpenSearch, Elasticsearch or Azure AI Search |
| fastembed cross-encoder on the top 20 | A reranking service (Cohere Rerank, a hosted cross-encoder, Vertex AI ranking) |
| `feedgap retrieval` with the answer key | An offline retrieval eval on a labelled query set, run before ranking changes ship |

```mermaid
flowchart LR
    FEED[Feed JSONL] --> VIEW[FeedView.of]
    VIEW --> IDX[(In-memory SQLite)]
    IDX --> ATTR[attribute_values<br/>pack units, NULL if rejected]
    IDX --> FTS[listing_text<br/>FTS5 + BM25]
    VIEW -. FEEDGAP_EMBEDDINGS=on .-> EMB[fastembed vectors]
    ATTR --> SP[search_products]
    FTS --> KW[keyword ranking]
    EMB --> VEC[embedding ranking]
    KW --> RRF[RRF k=60]
    VEC --> RRF
    KW -. embeddings off .-> RR{FEEDGAP_RERANKER}
    RRF --> RR
    RR -- on --> CE[cross-encoder<br/>top 20]
    RR -- off --> ST[search_text]
    CE --> ST
    SP --> EVAL[feedgap retrieval]
    ST --> EVAL
    KEY[Answer key] --> EVAL
```

### 11. The standard RAG pipeline, step by step

A common reference design has two pipelines: a **data pipeline** (raw sources → extract and clean →
chunking → embedding model → vector database) and a **RAG pipeline** (user question → query rewrite →
hybrid retrieval → reranking → deduplication → context assembly → LLM generation). FeedGap follows it
as **agentic retrieval**: the search steps are tools the shopper calls as often as it needs, not one
fixed pass.

| Step | FeedGap | Why |
|---|---|---|
| Raw sources | The merchant feed (JSONL) and spec images; ABO later | A feed is the data an AI shopper gets |
| Extract and clean | Feed import, unit conversion, gap scan (stage 1) | It already exists |
| Chunking | **None**: one product listing is one document | Listings are about 100 words; splitting one would separate a product's facts |
| Embedding model | fastembed `bge-small`, optional | Decision 4 |
| Vector database | **In-memory vectors** | 60 products; the production mapping names pgvector or Qdrant |
| User question | The mission request | |
| Query rewrite | **Done by the agent**: the model turns the request into filters and search words | A separate rewrite step would duplicate the shopper's own job |
| Hybrid retrieval | BM25 and embeddings, fused by RRF | Decisions 3 to 5 |
| Reranking | Cross-encoder on the top 20, optional | Decision 6 |
| Deduplication | RRF merges rankings by product ID, so each product appears once | One document per product |
| Context assembly | **Done by the agent**: it reads the listings it chooses with `get_product` | The agent decides what to read |
| LLM generation | `submit_pick`, a validated structured answer | Stage 2 |

```mermaid
flowchart LR
    ASK[Mission request] --> AGENT[Shopper LLM]
    AGENT -- writes filters --> SP[search_products<br/>SQL]
    AGENT -- writes words --> ST[search_text<br/>BM25 + embeddings, RRF, rerank]
    SP --> AGENT
    ST --> AGENT
    AGENT -- reads listings --> GP[get_product]
    GP --> AGENT
    AGENT --> PICK[submit_pick<br/>structured answer]
```

### 12. Richer listing text in the generator

Found at checkpoint 1: on the generated catalog, `quiet` matched no listing and `family` matched
nearly every dishwasher. Every description came from one template ("built for everyday family use"),
so text search had almost nothing to find, and its numbers would have measured the template, not
the methods. The user chose to enrich the generator.

- `src/feedgap/synth/phrases.py` holds, for each category and field, a few sentences for a **low**
  value (in the bottom third of the pack's range) and a **high** value (the top third), only where a
  shop would say it. For example, quiet (low noise) gets a phrase, but loud does not.
- Rendering adds one sentence per field whose true value is in a band, after the opening sentence.
  The opener becomes "built for everyday use".
- A sentence is picked with `zlib.crc32` of the product ID and field, not the generator's random
  stream. So the same seed gives the same values, planted problems and answer key, and only the
  descriptions change.
- **No digits** appear in a phrase, so no phrase states a value. The gap scan, the conflict check,
  the answer key and a shopper's rule that a requirement is confirmed only by a stated value are all
  unaffected.
- **No phrase for a planted field:** the draft records which fields were planted, and rendering skips
  them. "Slimline" on a product whose width the feed hides would be a hint FeedGap's problem must not
  get for free, and it would inflate hidden-fact recall.

Alternatives considered:

- **Keeping the catalog and reporting the limit:** the stage's retrieval numbers would then say
  little about the methods.
- **Writing listings with an LLM:** each run would need paid calls, and it would be neither
  reproducible nor checkable.
- **Phrases that include values ("only 42 dB"):** these would change what the gap scan and the
  conflict check see, and so the stage 1 answer key.

### 13. Where the code lives

`src/feedgap/retrieval/` holds:

- `index.py`: building the index, SQL filters and keyword search;
- `embeddings.py`: the `Embedder` protocol, `FastEmbedder` and cosine ranking;
- `fusion.py`: RRF;
- `rerank.py`: the `Reranker` protocol, `FastReranker` and reranking the top 20;
- `settings.py`: the embedding and reranker settings;
- `queries.py` with `data/queries.json`;
- `truth.py`: true values and relevance;
- `metrics.py`;
- `report.py`: the table text.

The shop tools call into it: `FeedView` carries the index, and `shopper_tools(view, mission,
embedder=None, reranker=None)` adds `search_text`. The CLI gains `feedgap retrieval` and `shop --prompt`.

## Risks / Trade-offs

- [Text search lets the shopper find products whose attributes the feed leaves empty, which could
  shrink the losses FeedGap measures] → The filter rule is unchanged, the hidden-fact recall shows
  exactly how much each method recovers by problem kind, and `--prompt shopper/v1` stays available.
  Stage 5 can run both.
- [Queries tuned, on purpose or not, to the generator's template text inflate keyword scores] → The
  queries are written in customer words before results are seen, are frozen in the query file, and the
  stage doc reports results as they come out.
- [Float equality in SQL differs from `Decimal`] → The equivalence test over every mission and a grid
  of filters, plus the unchanged `shopper-tools` tests.
- [The first run with embeddings on downloads about 67 MB, and fails offline] → It is off by default.
  The cache is in `data/models/`, so the download happens once, and a failed download fails the command
  with fastembed's error, before any chat model call.
- [A reranker trained on web search passages may not help, or may hurt, on short product listings] →
  It is off by default, and the `+rerank` rows in `feedgap retrieval` show its effect either way. The
  stage doc reports whichever it is.
- [onnxruntime makes the dev and CI install larger] → It is one wheel with no PyTorch, and the uv cache
  in CI keeps it to one download per lockfile change.
- [fastembed's numpy types leak into strict pyright] → They are converted to `tuple[float, ...]` inside
  the one adapter module, so no other module imports numpy.
- [An in-memory SQLite connection is tied to the thread that made it] → It's fine for one shopper per
  process now; stage 5 decides between one index per worker and a shared read-only connection.

## Migration Plan

There is no data migration: the index is built per run and never saved. New runs record prompt
`shopper/v2` and a new tool fingerprint, and old runs in the store are untouched. To go back, use
`feedgap shop --prompt shopper/v1` (it keeps the five tools), or revert the stage commits.
