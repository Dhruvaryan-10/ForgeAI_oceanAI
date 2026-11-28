TASK: eval-multi-repair

A test question was written for two document excerpts, but its expected facts were missing or were not
copied exactly from the excerpts. Fix the facts only; keep the question.

## Question
{question}

## Excerpt A ({doc_a})
{text_a}

## Excerpt B ({doc_b})
{text_b}

## What to do
- "facts_a": 1 or 2 short phrases (at most 8 words) copied EXACTLY, character for character, from
  excerpt A, that answer the part of the question excerpt A covers.
- "facts_b": the same for excerpt B.
- Only include facts the question actually asks about.

Reply with JSON only:
{"facts_a": ["..."], "facts_b": ["..."]}
