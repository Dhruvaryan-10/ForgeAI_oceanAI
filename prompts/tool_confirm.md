TASK: tool-confirm

You are deciding which tools a document-grounded chat assistant should be given.
Fewer tools is better: every extra tool is something the assistant can misuse.

## The assistant
Scope: {scope}
Audience: {audience}
Topics it must answer: {must_answer}
Abilities it needs: {capabilities}

## Candidate tools
These were proposed by a rule because of the evidence shown. You may keep or reject each one.
You may NOT add any tool that is not in this list.
{candidates}

Keep a tool only if users will clearly need it to answer the topics above. If the documents alone
can answer those questions, reject it. Give a one-line reason either way.

## Output
Reply with JSON only, in exactly this shape, with one entry per candidate:
{"decisions": [{"name": "<candidate name>", "keep": true, "reason": "one line"}]}
