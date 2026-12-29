# Spec Delta

## Purpose

Turns a product's spec image into a plain-text transcript with the `vision` role's model, so the
Fixer can quote what the image says and code can check that quote.

## ADDED Requirements

### Requirement: The image a job reads
An image job SHALL read the product's first image in its `images` list, resolved against the feed
file's folder. A product with no image, or whose first image file doesn't exist, SHALL end its job
`not_found` with a reason naming the missing image, and SHALL make no model call.

#### Scenario: No image
- **WHEN** an image job's product has an empty `images` list
- **THEN** the job ends `not_found` with a reason saying the product has no image, and no call is
  made

#### Scenario: A relative path
- **WHEN** the feed is `data/generated/feed.jsonl` and the product's first image is
  `images/DW-010.png`
- **THEN** the job reads `data/generated/images/DW-010.png`

### Requirement: What the transcription call is shown
The transcription call SHALL be shown the prompt `transcriber/v1` and the image, and nothing else:
not the job's field, not the product's text or attributes, and not any answer key. It SHALL use the
`vision` role's model, and the call SHALL record that prompt ID and the role `vision`.

#### Scenario: The field stays out
- **WHEN** an image job for the width of DW-010 is transcribed
- **THEN** the messages sent are the prompt, the same for every image, and the image itself, with
  no text from the job, the product's feed line or the answer key

### Requirement: The transcript
The transcript SHALL be the reply's text, with no tool call: the text of the image copied as it is
written, one line per row of a table. A reply with no text SHALL end the job `not_found` with a
reason saying the image couldn't be read. A failed call SHALL end the job `error`, as any failed call
does.

#### Scenario: A spec table
- **WHEN** the image shows a table row `Width` with value `55.5 cm`
- **THEN** a transcript line holds `Width` and `55.5 cm`

#### Scenario: An empty reply
- **WHEN** the vision model replies with no text
- **THEN** the job ends `not_found` and no Fixer call is made

### Requirement: One transcription per image
Two jobs on the same image, with the same model and prompt, SHALL make one transcription call: the
second job SHALL get the same transcript from the response cache, recorded as cached.

#### Scenario: Two fields of one product
- **WHEN** a product has image jobs for its width and its height
- **THEN** one transcription call reaches the provider, and the second job's transcription call is
  recorded as cached
