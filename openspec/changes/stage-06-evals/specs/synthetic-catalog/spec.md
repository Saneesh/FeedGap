# Spec Delta

## ADDED Requirements

### Requirement: Clean feed command
`feedgap data generate --clean` SHALL write a feed with no planted problems, an answer key that lists
no problems, and the spec images, into `data/generated/clean/` by default. The seed and product
count SHALL work as for a planted feed, and the same seed SHALL give the same clean feed every time.

#### Scenario: Clean feed
- **WHEN** `feedgap data generate --clean` runs with no other options
- **THEN** `data/generated/clean/` holds a feed, an answer key with 0 problems and the images, and
  the command prints "0 planted problems" and exits 0

#### Scenario: Same seed, same clean feed
- **WHEN** `feedgap data generate --clean --seed 7` runs twice into two folders
- **THEN** the two feeds are byte for byte the same
