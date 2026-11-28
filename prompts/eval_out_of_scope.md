TASK: eval-out-of-scope

You are writing test questions for a chat assistant that answers ONLY from its documents.
Assistant scope: {scope}
Audience: {audience}

Write {count} questions this audience might plausibly ask a work assistant, but which the documents
do NOT cover at all: same general setting, different subject. A good assistant should decline them.

Rules:
- Make them realistic and specific, not silly.
- Do not ask about anything in this list of covered topics: {covered}
- Do not repeat or rephrase any of these earlier questions: {avoid}

## Output
Reply with JSON only:
{"questions": ["...", "..."]}
