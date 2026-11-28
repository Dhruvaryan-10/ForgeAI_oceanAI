TASK: draft-requirements

Write the specification for a chat assistant that answers questions using ONLY the documents listed below.

## Brief
{brief}

## Documents available (name, type, size, opening text)
{doc_previews}

## Clarifying questions and answers
{clarifications}
Where an answer is missing, choose a sensible default that fits the brief and the documents.

## Fields to fill
- agent_name: a short, plain name for the assistant.
- scope: one or two sentences on what it covers and what it does not.
- audience: who will talk to it.
- tone: how it should sound, in a few words.
- must_answer_topics: {min_topics} to {max_topics} specific subjects users will ask about. Each must be something the
  documents could plausibly answer. Write each as a short noun phrase naming a SUBJECT the documents describe
  (for example "carry-over of unused leave" or "supplier lead times"), not a full question and never an action
  ("search the catalog", "compare prices"): actions belong in needs_capabilities.
- must_refuse_topics: subjects the assistant must decline, such as personal advice outside the documents,
  legal judgements, or anything the brief rules out.
- needs_capabilities: what the assistant must be able to do, in plain words (for example
  "find the relevant policy section and quote it", "say clearly when the documents do not cover a question").
  Describe abilities only. Never write tool, function or API names.

## Output
Reply with JSON only, no commentary, in exactly this shape:
{"agent_name": "...", "scope": "...", "audience": "...", "tone": "...",
 "must_answer_topics": ["..."], "must_refuse_topics": ["..."], "needs_capabilities": ["..."]}
