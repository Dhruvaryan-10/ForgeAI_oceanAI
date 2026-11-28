TASK: groundability-check

Decide whether the excerpts below contain enough information to answer user questions about one topic.
Judge only from the excerpts. Do not use outside knowledge, and do not assume facts that are not written there.

## Topic
{topic}

## Excerpts from the documents
{excerpts}

## How to answer
- "yes": the excerpts state the facts needed to answer typical questions on this topic.
- "partial": the excerpts mention the topic but leave important details out.
- "no": the excerpts do not really cover this topic, even if some words match.

Reply with JSON only, no commentary, in exactly this shape:
{"verdict": "yes" | "partial" | "no", "reason": "one short sentence"}
