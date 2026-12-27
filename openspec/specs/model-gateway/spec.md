# model-gateway Specification

## Purpose

The one point every model call goes through: it retries failed calls, shares rate limits across
parallel runs, caches replies, prices each call, enforces budget caps, and labels each call with its
run's context.

## Requirements

### Requirement: Every model call goes through the gateway
Every model call made by a shopper, agent or workflow, SHALL go through the gateway, which returns
the reply with the call's cost, the number of attempts, the seconds spent waiting for the rate limit,
and whether the reply came from the cache.

#### Scenario: Call result
- **WHEN** a run makes one model call that succeeds on the first attempt with no wait
- **THEN** the call's result has 1 attempt, 0 seconds waited, not cached, and the cost of its tokens

### Requirement: Retries with backoff
The gateway SHALL retry a call that fails with a rate limit (HTTP 429), a server error (5xx) or a
timeout, up to `FEEDGAP_GATEWAY_RETRIES` times (default 3), waiting longer each time and at least
the provider's `retry-after` when one is given. Any other error SHALL NOT be retried.

#### Scenario: Two rate limits, then a reply
- **WHEN** a call fails twice with HTTP 429 and then succeeds
- **THEN** the run gets the reply, the call records 3 attempts, and the waits grow between attempts

#### Scenario: A bad request is not retried
- **WHEN** a call fails with HTTP 400
- **THEN** the error reaches the run after 1 attempt

#### Scenario: Retries run out
- **WHEN** a call fails with HTTP 503 more times than the retry limit allows
- **THEN** the run ends with outcome `error`, naming the last error and the number of attempts

### Requirement: A daily limit stops instead of waiting
When the provider's `retry-after` is longer than `FEEDGAP_GATEWAY_MAX_WAIT` (default 60 seconds),
the gateway SHALL NOT wait: the call SHALL fail as rate limited, saying how long the provider asked
to wait.

#### Scenario: Daily token limit reached
- **WHEN** a call fails with HTTP 429 and `retry-after` of 3600 seconds
- **THEN** the call fails at once as rate limited, naming the 3600 seconds

### Requirement: Shared rate limit
The gateway SHALL keep every run in the process within `FEEDGAP_RATE_RPM` requests a minute (default
30) and `FEEDGAP_RATE_TPM` tokens a minute (default 8000), counting a call's tokens as the provider
reports them, by waiting before a call that would go over. The wait SHALL be recorded on the call.

#### Scenario: Requests over the limit wait
- **WHEN** the limit is 2 requests a minute and three calls start at once, with a test clock
- **THEN** two calls go at once, and the third waits until a minute after the first

#### Scenario: Token limit
- **WHEN** the limit is 1000 tokens a minute and the calls in the last minute used 900
- **THEN** the next call waits until enough of those tokens are older than a minute

### Requirement: Response cache
With `FEEDGAP_CACHE=on` (the default), the gateway SHALL store each reply in a SQLite file
(`data/cache/responses.sqlite` by default), keyed by the model, the messages, the tools, the call
settings and the run's repeat number. A call with the same key SHALL get the stored reply without a
provider call, recorded as cached, with cost 0 and no rate-limit wait. `off` turns the cache off.

#### Scenario: Same call twice
- **WHEN** the same model, messages, tools and repeat number are called twice
- **THEN** the provider is called once, and the second result is marked cached, with 0 attempts and cost 0

#### Scenario: Another repeat is not a cache hit
- **WHEN** two calls are the same except for the repeat number
- **THEN** both are sent to the provider

#### Scenario: Cache off
- **WHEN** `FEEDGAP_CACHE=off` and the same call is made twice
- **THEN** the provider is called twice

### Requirement: Run budget cap
Before each call, the gateway SHALL stop the run when the run's cost so far plus the most the call
could cost would pass `FEEDGAP_RUN_BUDGET` (US dollars, default 0.02). The most a call could cost is
its input, estimated from the message text at one token per three characters, plus the output token
cap, at the model's prices. The run SHALL end with outcome `budget`, keeping its steps.

#### Scenario: Run stopped by its cap
- **WHEN** the run cap is $0.001 and the first call cost $0.0008
- **THEN** the second call isn't made, and the run ends with outcome `budget` and one step

#### Scenario: Unpriced model
- **WHEN** the model has no price in the price file
- **THEN** no run cap applies, and the run's header says the cost is unknown and uncapped

### Requirement: Call context
Each call SHALL carry the run ID, the batch ID (or none), the persona ID (or none), the runner
(`agent` or `workflow`), the repeat number and the merchant ID. The merchant ID SHALL be the feed's
`merchant_id` when every product shares one, and a feed with several SHALL be refused before any
call, naming them.

#### Scenario: Merchant from the feed
- **WHEN** every product in the feed has merchant ID `demo`
- **THEN** each call's context and the run record have merchant `demo`

#### Scenario: Several merchants
- **WHEN** the feed has products from merchants `demo` and `acme`
- **THEN** the command fails before any model call, naming both

### Requirement: Gateway settings are checked
The gateway settings SHALL come from the environment or `.env`. A value that isn't valid (a negative
budget, a rate of 0, a cache value other than `on` or `off`) SHALL be a configuration error, named,
before any model call.

#### Scenario: Negative budget
- **WHEN** `FEEDGAP_RUN_BUDGET=-1`
- **THEN** the command fails before any model call, naming `FEEDGAP_RUN_BUDGET`
