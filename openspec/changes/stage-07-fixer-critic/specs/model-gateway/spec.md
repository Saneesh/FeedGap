# Spec Delta

## MODIFIED Requirements

### Requirement: Every model call goes through the gateway
Every model call made by a shopper, agent or workflow, or by the Fixer or the Critic, SHALL go
through the gateway, which returns the reply with the call's cost, the number of attempts, the
seconds spent waiting for the rate limit, and whether the reply came from the cache.

#### Scenario: Call result
- **WHEN** a run makes one model call that succeeds on the first attempt with no wait
- **THEN** the call's result has 1 attempt, 0 seconds waited, not cached, and the cost of its tokens

#### Scenario: A Fixer call
- **WHEN** a fix job's Fixer call succeeds
- **THEN** its result has the same fields, and its cost counts toward the job's and the fix run's
  budgets

### Requirement: Call context
Each call SHALL carry the run ID, the batch ID (or none), the persona ID (or none), the runner
(`agent`, `workflow`, `fixer` or `critic`), the repeat number and the merchant ID. A fix job's calls
SHALL share one run ID. The merchant ID SHALL be the feed's `merchant_id` when every product shares
one, and a feed with several SHALL be refused before any call, naming them.

#### Scenario: Merchant from the feed
- **WHEN** every product in the feed has merchant ID `demo`
- **THEN** each call's context and the run record have merchant `demo`

#### Scenario: Several merchants
- **WHEN** the feed has products from merchants `demo` and `acme`
- **THEN** the command fails before any model call, naming both

#### Scenario: A fix job's calls
- **WHEN** a fix job makes a Fixer call and then a Critic call
- **THEN** both carry the job's run ID, with runners `fixer` and `critic`
