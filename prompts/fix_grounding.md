TASK: fix-grounding

An assistant that must answer ONLY from document excerpts made claims that were not supported.
Rewrite its grounding rule so this stops. You are writing ONE section of its system prompt, not the
whole prompt.

## Current grounding section
{current}

## Failing examples (question, what the assistant said, what the documents support)
{examples}

## Write
3 to 6 short imperative sentences in the second person ("Only state facts that ..."). Be concrete:
say what to do when the excerpts are partial or silent, and to copy numbers exactly from the excerpts.
Do not mention these specific examples. Output ONLY the section text, no heading and no code fences.
