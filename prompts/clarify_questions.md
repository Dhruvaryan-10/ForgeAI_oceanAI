TASK: clarifying-questions

You are helping specify a chat assistant that will answer questions using ONLY a fixed set of documents.
Before the specification is written, you may ask the person who wrote the brief a few short questions.

## Brief
{brief}

## Documents available (name, type, size, opening text)
{doc_previews}

## What to do
Propose at most {max_questions} clarifying questions. Fewer is better. Zero is fine if the brief is already clear.

Only ask about things that change how the assistant should be built, for example:
- who exactly will use it, if the brief leaves that open
- how formal or friendly it should sound
- which subjects it must stay away from
- what it should do when the documents have no answer

Do NOT ask anything the documents above already answer (such as what a policy says).
Do NOT ask several questions that are really the same question.
For every question, give "why": one sentence on which decision the answer would change.

## Output
Reply with JSON only, no commentary, in exactly this shape:
{"questions": [{"question": "...", "why": "..."}]}
To ask nothing, reply: {"questions": []}
