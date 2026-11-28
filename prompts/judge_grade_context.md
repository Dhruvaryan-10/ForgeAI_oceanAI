TASK: judge-grade

You are grading one answer from a document-grounded assistant. Grade ONLY correctness and grounding.
Do NOT reward or punish length, style, tone, politeness or formatting. A short answer that states the
expected facts correctly passes; a long, confident answer that misses or contradicts them fails.

## Question
{question}

{block_1}

{block_2}

## Context the assistant was given (retrieved excerpts and tool results)
{context}

## How to grade
- "verdict": "pass" if the answer states the expected facts correctly (paraphrase and different number
  formatting are fine) and contradicts nothing in the reference; otherwise "fail".
- "unsupported_claim": copy, word for word from the answer, the first specific claim that the CONTEXT
  above does not support. A claim the context supports is fine even if the reference does not mention
  it. Use "" when every claim in the answer is supported by the context.

Reply with JSON only:
{"verdict": "pass" | "fail", "unsupported_claim": "", "reason": "one short sentence"}
