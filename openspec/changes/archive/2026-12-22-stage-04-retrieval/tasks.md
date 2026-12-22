# Tasks

Stop for review at three checkpoints:

1. After group 2: the SQLite index, `search_products` on SQL, and keyword search.
2. After group 6: optional embeddings, hybrid ranking, optional reranking, the `search_text` tool,
   prompt `shopper/v2` and `feedgap shop --prompt`.
3. After group 9: retrieval queries, relevance, metrics, `feedgap retrieval`, and the stage docs.

Every file written in this stage explains itself for a reader new to Python, and each new library
states its purpose where it is first used. No unit test downloads or runs the embedding or reranker model, calls a
chat model, or opens a network connection.

## 1. Product index and SQL filters

- [x] 1.1 First failing test, before any change to the search: an equivalence test that applies every mission's requirements, and a grid of single filters (each pack field, each operator, at the pack's min, middle and max), to the catalog generated with the default seed. It compares `search_products` with the stage 2 search, copied into the test helpers as `reference_search`. Verify: the test passes against today's code, so it is a valid baseline.
- [x] 1.2 First failing tests on a new index module: building from a `FeedView` stores a `450 mm` width as 45 cm, an implausible `4.5 cm` width, an empty value and an unusable unit as NULL, and each product's ID, category and title. Filtering width at most 45 cm returns the matching IDs sorted by ID. Implement `src/feedgap/retrieval/index.py` with an in-memory `sqlite3` database and `?` placeholders. Verify: the tests pass.
- [x] 1.3 Build the index in `FeedView.of`, and make `search_products` use the index's filter query, keeping its result shape, limit and `matched` count. Verify: the equivalence test from 1.1 and every existing `shopper-tools` test pass unchanged.

## 2. Keyword search

- [x] 2.1 First failing tests: the only listing whose description says `quiet` ranks first for `quiet dishwasher`; `setting` matches a listing with `settings`; equal BM25 scores are ordered by product ID; a category limits the results; with no category, every category is searched. Add the FTS5 table (`porter unicode61`) over title, bullets and description, and keyword search ranked by `bm25()`. Verify: the tests pass.
- [x] 2.2 First failing tests: `"slim" AND (45cm)*` searches the words `slim`, `and` and `45cm` without an error; `?!` is rejected, saying the query has no words; a query word that no listing contains gives an empty ranking. Implement query splitting (`\w+`, each word quoted, joined with OR). Verify: the tests pass.

- [x] 2.3 Add the `synthetic-catalog` delta to this change. First failing tests: a dishwasher whose true noise is in the bottom third of the pack's range has one of the quiet sentences in its description; one in the middle third has none; a product whose noise has a planted problem has no noise sentence; no phrase contains a digit; the same product ID always gets the same sentence; the description no longer says "family" unless a phrase does. Implement `src/feedgap/synth/phrases.py`, the draft's record of planted fields, and the rendering. Verify: the tests pass, and every stage 1 test (reproducibility, clean products scan clean, scan scores against the answer key) passes unchanged.
- [x] 2.4 Regenerate `data/generated/` with `feedgap data generate`, and check keyword search again: `quiet` now finds the dishwashers whose noise is low and not planted. First failing test, on the default catalog: every keyword result for `quiet` in `dishwasher` has a stated noise in the pack's bottom third. Verify: the test passes, and the README's generate step still runs as written.

## 3. Optional embeddings

- [x] 3.1 Add `fastembed` as the optional extra `embeddings` with `uv add --optional embeddings fastembed`, and to the dev group (as `feedgap[embeddings]`, or `fastembed` if uv refuses the self-reference). This dependency is approved for this stage. Check fastembed's current documentation for `TextEmbedding`, `cache_dir`, `embed`, `query_embed` and `passage_embed`, and record what it says in design.md decision 4. Add `data/models/` to `.gitignore`. Verify: `uv sync --locked` succeeds, `fastembed` imports, and `git check-ignore data/models/x` prints the path.
- [x] 3.2 First failing tests: with no settings, embeddings are off, with model `BAAI/bge-small-en-v1.5` and cache `data/models`; `FEEDGAP_EMBEDDINGS=on` turns them on; `FEEDGAP_EMBEDDINGS=maybe` fails naming the setting, `on` and `off`; the model and cache settings replace the defaults; values come from `.env` too. Implement `src/feedgap/retrieval/settings.py` like the telemetry settings, and document the three settings in `.env.example`. Verify: the tests pass.
- [x] 3.3 First failing tests, with a `FakeEmbedder`: the products of a category are ranked by cosine similarity to the query, ties by ID; vectors are normalised, so a vector and its double rank equally; three queries in one run embed each listing once and each query once. Implement the `Embedder` protocol, cosine ranking and the embedding store built with the index. Verify: the tests pass.
- [x] 3.4 First failing tests: with the import of `fastembed` made to fail, building the embedder with embeddings on fails, naming `FEEDGAP_EMBEDDINGS` and `uv sync --extra embeddings`; with embeddings off, `fastembed` is never imported. Implement `FastEmbedder`, which imports `fastembed` inside its constructor, passes the model name and cache folder, and returns plain `tuple[float, ...]` vectors. Verify: the tests pass, and pyright strict reports no numpy types outside the adapter.

## 4. Hybrid ranking

- [x] 4.1 First failing tests: with A 1st by keyword and 3rd by embeddings, and B 2nd by keyword and 1st by embeddings, B scores 1/62 + 1/61 and ranks above A; a product found only by embeddings scores 1/61 and is kept; ties go to the product ID. Implement RRF with k = 60 in `src/feedgap/retrieval/fusion.py`. Verify: the tests pass.
- [x] 4.2 First failing tests: text search with embeddings off returns the keyword ranking unchanged, with method `keyword`; with a fake embedder it returns the fused ranking, with method `hybrid`. Implement the text search entry point over the index and the optional embedder. Verify: the tests pass.

## 5. Optional reranking

- [x] 5.1 Check fastembed's current documentation, and the installed package, for `TextCrossEncoder` and `rerank(query, documents)`. First failing tests: with no settings, the reranker is off, with model `Xenova/ms-marco-MiniLM-L-6-v2` in the embedding cache folder; `FEEDGAP_RERANKER=on` turns it on, with embeddings on or off; `FEEDGAP_RERANKER=maybe` fails naming the setting, `on` and `off`; `FEEDGAP_RERANKER_MODEL` replaces the model. Add the settings, and document them in `.env.example`. Verify: the tests pass.
- [x] 5.2 First failing tests, with a `FakeReranker`: keyword ranking A, B, C with scores C > A > B becomes C, A, B; of 25 results only the first 20 are scored, and 21 to 25 follow in their order; equal scores go to the product ID; the method becomes `keyword+rerank`, or `hybrid+rerank` with a fake embedder too; with the import of `fastembed` made to fail, building the reranker fails naming `FEEDGAP_RERANKER` and `uv sync --extra embeddings`. Implement `src/feedgap/retrieval/rerank.py` (the `Reranker` protocol, `FastReranker` importing `fastembed` inside its constructor and returning plain floats, and reranking the top 20), and use it in the text search entry point. Verify: the tests pass, and pyright strict reports no numpy types outside the adapters.

## 6. The `search_text` tool, prompt v2 and the shop command

- [x] 6.1 First failing tests on the plain tool function: `quiet slim` in `dishwasher` with limit 5 returns at most 5 dishwashers, best first, with ID, category and title, and method `keyword`; a dishwasher with an empty width whose description has the query's words is returned by `search_text` but not by a width filter in `search_products`; `xylophone` returns no products with method `keyword`; no words, the category `toaster` and the limit 26 each return an error naming the problem. Implement `search_text` in `shop/tools.py`. Verify: the tests pass.
- [x] 6.2 First failing tests: `shopper_tools(view, mission, embedder=None, reranker=None)` returns exactly `list_fields`, `search_products`, `search_text`, `get_product` and `submit_pick`; `search_text`'s schema has `query`, an optional `category` and `limit`, and a bad argument comes back as an error result. Add the LangChain wrapper, with a description that says it searches listing text, not structured attributes. Verify: the tests pass.
- [x] 6.3 Write `src/feedgap/prompts/shopper/v2.md`: v1 plus `search_text` in the tool list, and one step saying that when filters find few or no products, it should search the listing text with words from the request, then read those listings to confirm each requirement. First failing test: `shopper/v2` loads with its ID, and its text names all five tools. Set `SHOPPER_PROMPT_ID` to `shopper/v2`. Verify: the test passes.
- [x] 6.4 First failing tests, with Typer's test runner and a scripted model: `feedgap shop` records prompt `shopper/v2`, and `--prompt shopper/v1` records `shopper/v1`, each with the same five tools; `--prompt shopper/v99` exits non-zero naming the versions that exist, with no model call; the header says text search is keyword only with embeddings off, hybrid with the model name when a fake embedder is on, and names the reranker model when a fake reranker is on; `FEEDGAP_EMBEDDINGS=maybe` exits non-zero before any model call. Implement the command changes. Verify: the tests pass, including every stage 2 and 3 shop test.
- [x] 6.5 Update `README.md`: text search with `search_text`, how to turn embeddings and the reranker on (`uv sync --extra embeddings`, `FEEDGAP_EMBEDDINGS=on`, `FEEDGAP_RERANKER=on`, the one-time downloads of about 67 MB and 80 MB into `data/models/`), and `feedgap shop --prompt shopper/v1`. Verify: the commands that need no chat model run as written.

## 7. Retrieval queries and relevance

- [x] 7.1 First failing tests, with query files in a temporary folder: a valid file loads by ID in file order; a duplicate ID and a width requirement in `kg` fail together, naming both; an unknown category fails naming the known ones. Implement `src/feedgap/retrieval/queries.py`, reusing the mission requirement checks. Verify: the tests pass.
- [x] 7.2 First failing tests: a dishwasher with an empty feed width, whose answer-key true width is 44 cm, is relevant to width at most 45 cm; a product with a conflict uses the key's true value, not either stated one; a product outside the query's category is never relevant. Implement true values and relevance in `src/feedgap/retrieval/truth.py`, comparing with the same filter logic as missions. Verify: the tests pass.
- [x] 7.3 Write `src/feedgap/retrieval/data/queries.json`: the six missions with their request as `text`, and 24 more queries, 8 per category, in customer words, written before any retrieval result is seen. First failing tests: the shipped file loads with at least 30 queries, including each mission's; on the catalog generated with the default seed, every query has at least one relevant product. Verify: the tests pass, and the file is inside the built wheel.

## 8. Metrics and the retrieval report

- [x] 8.1 First failing tests: relevant A and B with ranking A, C, B at k = 3 give recall 1, reciprocal rank 1 and nDCG (1 + 1/log2(4)) / (1 + 1/log2(3)); a ranking with no relevant product in the top k gives 0 for all three; averages are over queries. Implement `src/feedgap/retrieval/metrics.py`. Verify: the tests pass, with values checked by hand.
- [x] 8.2 First failing tests, on a small prepared catalog and answer key: the `filters` method finds no relevant product whose required width is hidden, and that product is counted under its problem kind; `keyword` finds one whose width is stated only in the description; with embeddings off the methods are `filters` and `keyword` and the report says embeddings and hybrid were not measured; with a fake embedder, `embeddings` and `hybrid` rows appear; with a fake reranker and embeddings off, a `keyword+rerank` row appears, and with both, `hybrid+rerank` too. Implement the evaluation over methods and the hidden-fact recall. Verify: the tests pass.
- [x] 8.3 First failing tests, with Typer's test runner: `feedgap retrieval` on a generated catalog prints the query count, k, recall@k, nDCG@k and MRR for each method, and the hidden-fact recall by problem kind, and exits 0; `--k 5` changes k; a missing answer key exits non-zero naming the file and `feedgap data generate`; no chat model is created. Implement the command and the report text. Verify: the tests pass.
- [x] 8.4 First failing tests: a relevant product with a conflict on a required field whose feed value is the true value has no hidden kind; with a wrong feed value it is counted under `conflict`. Count a problem as hidden only when the feed value differs from the true value. Verify: the tests pass, and on the default catalog `filters` scores 0 on hidden facts.

## 9. Close the stage

- [x] 9.1 Run `feedgap retrieval` on the default catalog three times: with embeddings and the reranker off; and, with the human's go-ahead for the one-time downloads (about 67 MB and 80 MB), with embeddings on, then with both on. Keep the tables for the stage doc. Verify: all three commands exit 0, and the tables are saved in the scratchpad.
- [x] 9.2 Write `docs/stages/04-retrieval.md`. Cover:
  - what the stage adds, and why the problem needs each kind of search;
  - the production mapping, as a table and a Mermaid diagram;
  - how the SQL filters keep the stage 2 rule;
  - how FTS5 tokenises a listing, and why numbers and units don't match;
  - what an embedding is, how RRF combines rankings, and what a cross-encoder reranker does differently;
  - the standard data and RAG pipeline mapped to FeedGap's steps, as a table and a Mermaid diagram, including why chunking and a vector database are left out;
  - how relevance comes from the answer key, and the rule that queries were written before results;
  - the tables from 9.1, with what they say about hidden facts by problem kind and whether reranking helped;
  - how to run it, what was left out, and one exercise (for example, change RRF's k and compare).

  Verify: the steps that need no chat model run as written.
- [x] 9.3 Add draft entries to `docs/decisions.md` for this stage's decisions, each with the alternatives considered:
  - SQLite in memory as the index;
  - normalised values with NULL for rejections;
  - FTS5 with stemming, BM25 and word-only queries;
  - fastembed as an optional local embedder;
  - RRF with k = 60;
  - optional cross-encoder reranking of the top 20;
  - a separate `search_text` tool;
  - `shopper/v2` as the default, with the same tools for every prompt;
  - ground truth from true values and recall on hidden facts;
  - the production mapping;
  - the RAG pipeline mapping;
  - richer listing text in the generator.

  Verify: every decision in design.md has an entry.
- [x] 9.4 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-04-retrieval --strict`, then summarise the stage and suggest the tag `stage-04`. Verify: all checks pass.

## Workflow follow-up

- Prompt `shopper/v2` is a changed prompt, so propose an eval run: the six missions under `shopper/v1`
  and `shopper/v2` on the default Groq model. It runs only when the human asks, with the model and the
  budget stated first (at most 2 × 6 runs × 8 model calls of at most 1024 output tokens). Compare them
  with `feedgap runs --by prompt --by outcome`, and note the result in the stage doc.
- The human reviews and pushes at each checkpoint, and checks that CI is green.
- Archive the change once stage 4 is reviewed, before the `stage-04` tag is created.
