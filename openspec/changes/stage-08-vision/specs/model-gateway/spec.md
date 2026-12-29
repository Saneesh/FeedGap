# Spec Delta

## ADDED Requirements

### Requirement: Images in the estimate
The input estimate that the rate limit and the run budget use SHALL count each image in a call's
messages as the model's image tokens from the capabilities file, not as the characters of its
encoded data. The estimate for a call with no image SHALL be the same as before this change.

#### Scenario: One spec image
- **WHEN** a call to `groq:qwen/qwen3.8-27b` holds a 30 KB spec image and a short prompt
- **THEN** its input estimate is 2,048 tokens for the image plus the prompt's estimate, below the
  free tier's 8,000 tokens a minute

#### Scenario: A text-only call
- **WHEN** a shopper call with no image is estimated
- **THEN** the estimate is exactly what it was before images were counted
