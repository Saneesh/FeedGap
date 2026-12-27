# tracing Specification

## Purpose

Turns every shopper run into one trace that a trace viewer can show step by step: what the model was
sent, what it replied, which tools ran and what they returned, with tokens, cost and timing.

## Requirements

### Requirement: One trace per run
Each shopper run SHALL produce one trace: a run span (kind AGENT) whose children are one span per model
call (kind LLM), and under each model call one span per tool call it asked for (kind TOOL), in the
order they happened. The run record SHALL hold the trace's ID.

#### Scenario: A run that searches, reads and picks
- **WHEN** a scripted run searches, reads a product and picks it
- **THEN** its trace has one AGENT span, three LLM spans as its children, and one TOOL span under
  each LLM span, named `search_products`, `get_product` and `submit_pick`, and the record's trace ID
  is the trace's ID

### Requirement: Run span attributes
The run span SHALL carry the run ID, mission ID, prompt ID, persona ID, runner, batch ID, repeat
number, merchant ID, outcome, the customer's request as its input, and the pick as its output. A
value the run doesn't have (no persona, no batch) SHALL be left out. When the run ends `error`, the
span's status SHALL be error with the error text.

#### Scenario: A failed run
- **WHEN** a run's second model call raises an error
- **THEN** the run span's status is error with the error text, and its outcome attribute is `error`

#### Scenario: A batch run
- **WHEN** a workflow run with persona `careful/v1` runs as repeat 2 of batch `B1` on merchant `demo`
- **THEN** its run span carries those five values

#### Scenario: A run without a persona
- **WHEN** a run has no persona and no batch
- **THEN** its run span has no persona or batch attribute

### Requirement: Model call span attributes
Each model call span SHALL carry, with OpenInference names, the model name, the provider, the prompt
ID as the prompt template version, the messages sent and the reply, the input, output, total,
reasoning and cache-read tokens, the cost, and the finish reason. A value the provider didn't report
SHALL be left out, not set to zero.

#### Scenario: Tokens and cost on a model call
- **WHEN** a step reports 1,200 input tokens, 60 output tokens, 30 reasoning tokens and 1,000
  cache-read tokens, for a priced model
- **THEN** its span has `llm.token_count.prompt` 1200, `llm.token_count.completion` 60,
  `llm.token_count.total` 1260, `llm.token_count.completion_details.reasoning` 30,
  `llm.token_count.prompt_details.cache_read` 1000, `llm.cost.total` equal to the step's cost,
  `llm.model_name`, `llm.provider` and `llm.prompt_template.version` `shopper/v1`

#### Scenario: Reasoning tokens not reported
- **WHEN** a step's reply reports no reasoning tokens
- **THEN** its span has no reasoning token attribute

### Requirement: Tool call span attributes
Each tool call span SHALL carry the tool name, the arguments as its input and the result text as its
output. A tool result that is an error SHALL be marked on the span.

#### Scenario: A rejected pick
- **WHEN** the model submits a pick for a product that isn't in the feed
- **THEN** the `submit_pick` span's output is the error result and the span is marked as an error
  result

### Requirement: Export to Phoenix
When tracing is on, spans SHALL be sent over OTLP HTTP to `http://127.0.0.1:6006/v1/traces` by
default, or to the endpoint set in `FEEDGAP_TRACES_ENDPOINT`, under the project name `feedgap`.
`FEEDGAP_TRACING=off` SHALL turn tracing off; any other value than `on` or `off` is a configuration
error.

#### Scenario: Tracing turned off
- **WHEN** `FEEDGAP_TRACING=off` is set and a run completes
- **THEN** no span is exported and no network connection is opened for tracing

#### Scenario: Unknown setting
- **WHEN** `FEEDGAP_TRACING=maybe` is set
- **THEN** loading the configuration fails, naming `FEEDGAP_TRACING` and the allowed values

### Requirement: A missing trace viewer never fails a run
When spans can't be sent (Phoenix isn't running, say), the run SHALL complete and be recorded as
usual, one warning SHALL say where spans were sent and how to start Phoenix, and the command SHALL
wait no more than 5 seconds for the export before exiting.

#### Scenario: Phoenix not running
- **WHEN** a run completes and the trace endpoint refuses the connection
- **THEN** the run is printed and saved, its exit code is unchanged, and one warning names the
  endpoint

### Requirement: Gateway attributes on model call spans
Each model call span SHALL carry whether the reply came from the cache, the number of attempts, and
the seconds spent waiting for the rate limit. A call the gateway refused for the run's budget SHALL
not produce a model call span; the run span's outcome says `budget`.

#### Scenario: A cached call
- **WHEN** a model call's reply comes from the cache
- **THEN** its span says cached, with 0 attempts to the provider and cost 0

#### Scenario: A retried call
- **WHEN** a call succeeds on its third attempt after waiting 1.5 seconds for the rate limit
- **THEN** its span has 3 attempts and a rate-limit wait of 1.5 seconds
