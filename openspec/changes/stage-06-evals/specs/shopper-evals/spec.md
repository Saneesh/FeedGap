# Spec Delta

## Purpose

Measures shopper setups on a clean feed against a written quality bar, and finds the cheapest setup
that clears it, judged by cost per completed mission.

## ADDED Requirements

### Requirement: The eval set
The eval set SHALL be the chosen personas × the chosen missions × repeats, `core` missions and every
persona with 1 repeat by default, run on a clean feed. It SHALL refuse a mission that has no
relevant product on that feed, naming it, since no setup could pass it.

#### Scenario: Default eval set
- **WHEN** the eval set is built with no options on the default clean feed
- **THEN** it holds 3 personas × 6 core missions × 1 repeat = 18 cells per setup

#### Scenario: A mission nothing fits
- **WHEN** a chosen mission has no relevant product on the clean feed
- **THEN** building the eval set fails, naming the mission, and no model call is made

### Requirement: Setups
A setup SHALL be a runner, a reasoning effort (or none, meaning the provider's default) and a max
steps, with the prompt and the model. Its ID SHALL read `runner/effort/max-steps`, such as
`agent/low/4` or `workflow/medium/3`; a workflow's max steps SHALL be its fixed 3 calls.

#### Scenario: Setup IDs
- **WHEN** the setups for agent with effort low and 4 steps, and workflow with no effort, are named
- **THEN** their IDs are `agent/low/4` and `workflow/default/3`

### Requirement: A run passes when the customer got the right outcome
A judged run SHALL pass when its verdict is `right_pick`, or `right_no_pick` when no product fits.
Any other verdict SHALL fail it. A `not_judged` run SHALL count as failed, and the report SHALL
show how many there were.

#### Scenario: Verdicts to pass and fail
- **WHEN** a setup has runs judged `right_pick`, `wrong_pick`, `missed` and `not_judged`
- **THEN** 1 passes, 3 fail, and the report shows 1 not judged

### Requirement: Setup scores
For each setup, the scores SHALL be the pass rate with its 95% Wilson interval, the cost per
completed mission (total cost ÷ passing runs, or none when no run passed), the median calls per run,
and the median and 95th percentile run latency. Cached calls SHALL count at their original cost.

#### Scenario: Cost per completed mission
- **WHEN** a setup's 4 runs cost $0.004 in all and 3 of them pass
- **THEN** its cost per completed mission is $0.00133 and its pass rate 0.75, with a Wilson interval
  of about 0.30 to 0.95

#### Scenario: Nothing passed
- **WHEN** no run of a setup passes
- **THEN** its cost per completed mission is shown as "none" and it can't be chosen

#### Scenario: Cached calls keep their cost
- **WHEN** a run's calls come from the response cache
- **THEN** its cost in the setup's scores is what the calls cost when first made, not 0

### Requirement: Scores per persona
The scores SHALL also be given per persona within each setup, so a setup that passes overall but
fails one shopping style can be seen.

#### Scenario: One weak persona
- **WHEN** a setup passes every `careful` and `text_first` run and half of the `hurried` runs
- **THEN** the report shows each persona's pass rate under that setup

### Requirement: The quality bar file
The quality bar SHALL be a versioned file holding an ID (such as `bar/v1`), a minimum pass rate
between 0 and 1, and the reason it was chosen. A setup SHALL clear the bar when its pass rate is at
least the minimum. A missing or invalid file SHALL be reported with every problem it has.

#### Scenario: A setup clears the bar
- **WHEN** the bar's minimum pass rate is 0.9 and a setup passes 17 of 18 runs
- **THEN** the setup clears the bar

#### Scenario: Invalid bar file
- **WHEN** the bar file has no ID and a minimum pass rate of 1.5
- **THEN** loading it fails, naming both problems

### Requirement: The baseline
The report SHALL mark as the baseline the setup that matches today's defaults: agent, no reasoning
effort, 8 steps, `shopper/v2`. It SHALL show each other setup's pass rate and cost per completed
mission next to the baseline's.

#### Scenario: Baseline marked
- **WHEN** a sweep includes `agent/default/8`
- **THEN** the report marks it as the baseline and shows the others' difference from it

### Requirement: Sweep
`feedgap evals sweep` SHALL run one swarm batch over the eval set for every setup in the grid on the
clean feed. The grid is runners × efforts × max steps; the default is `agent` × low, medium, high ×
4, 8 and `workflow` × low, medium, high, giving 9 setups. A workflow SHALL take no max steps from
the grid.

#### Scenario: Default grid
- **WHEN** `feedgap evals sweep --dry-run` runs with no grid options
- **THEN** it lists 9 setups and 162 cells, and makes no model call

#### Scenario: A one-setup sweep is the baseline run
- **WHEN** `feedgap evals sweep --runners agent --efforts default --max-steps 8` runs
- **THEN** the batch has one setup, `agent/default/8`, with 18 cells

### Requirement: Cheapest setups run first
The sweep SHALL run setups in order of their estimated cost per run, cheapest first, from the
store's measured average for that runner and steps when it has one and from the price estimate
otherwise.

#### Scenario: Workflow before agent
- **WHEN** the store's runs show the workflow costs less per run than the agent
- **THEN** the workflow setups' cells come before the agent's

### Requirement: A setup that can't clear the bar stops
When a quality bar file exists, a setup SHALL stop as soon as its failed runs make the bar out of
reach for its remaining cells, and its unrun cells SHALL be skipped, also on resume. Without a bar
file, no setup stops early.

#### Scenario: Eliminated after two failures
- **WHEN** the bar is 0.9, a setup has 18 cells, and 2 of its runs have failed
- **THEN** the setup's remaining cells are skipped, and the batch summary names it as eliminated
  with its runs so far

#### Scenario: Resume keeps it eliminated
- **WHEN** a sweep with an eliminated setup is resumed
- **THEN** none of that setup's skipped cells run

#### Scenario: Elimination turned off
- **WHEN** a sweep is resumed with `--no-eliminate`
- **THEN** the skipped cells of eliminated setups run too

### Requirement: Evals report
`feedgap evals report --batch ID` SHALL print one line per setup:
- its ID, runs and pass rate with interval;
- its cost per completed mission, and calls and latency;
- whether it cleared the bar or was eliminated;
- the scores per persona.

It SHALL then name the cheapest setup that clears the bar, by cost per completed mission, or say
that none does. It makes no model call.

#### Scenario: Recommendation
- **WHEN** `workflow/low/3` and `agent/low/4` both clear the bar, and the workflow's cost per
  completed mission is lower
- **THEN** the report recommends `workflow/low/3`

#### Scenario: No setup clears the bar
- **WHEN** no setup in the batch clears the bar
- **THEN** the report says so, names the best pass rate, and recommends nothing

#### Scenario: No bar yet
- **WHEN** there is no quality bar file
- **THEN** the report prints the scores, says no bar is set, and recommends nothing

#### Scenario: An unfinished setup
- **WHEN** a setup that wasn't eliminated has run 3 of its 18 cells, all passing
- **THEN** the report shows it as unfinished with its runs so far, and doesn't recommend it, since
  a pass rate over part of the eval set can't be compared with the others'

### Requirement: Choosing the setup
`feedgap evals choose --batch ID --setup ID` SHALL write the chosen setup file. The file holds:
- the setup (runner, effort, max steps, prompt, model);
- the bar ID it cleared and its measured pass rate;
- its cost per completed mission, and a cost tolerance (default 10%);
- the batch it came from;
- the batch's eval set (personas, missions and repeats) and the clean feed's fingerprint, so the
  gate can replay the same runs without the run store.

The command SHALL refuse a setup that didn't clear the bar or isn't in the batch.

#### Scenario: Choose a setup
- **WHEN** `feedgap evals choose` names a setup that cleared the bar
- **THEN** the chosen setup file holds its setup, scores, bar ID and batch, and the command exits 0

#### Scenario: Refuse a failing setup
- **WHEN** `feedgap evals choose` names a setup that was eliminated
- **THEN** it exits non-zero, saying the setup didn't clear the bar, and writes nothing
