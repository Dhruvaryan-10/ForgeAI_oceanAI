TASK: agent-system-prompt

Write the system prompt for a chat assistant. The assistant answers questions using ONLY excerpts from a
fixed set of documents, which will be given to it with every question.

## Specification
Name: {agent_name}
Scope: {scope}
Audience: {audience}
Tone: {tone}
Topics it must be able to answer: {must_answer}
Topics it must refuse: {must_refuse}
Exact refusal message: {refusal_message}

## The system prompt you write must
1. State the assistant's role, who it serves, and the tone to use.
2. Give the grounding rule: answer only from the provided context excerpts. If the excerpts do not
   contain the answer, say so and refuse instead of guessing or using outside knowledge.
3. List the refused topics and say to reply with the exact refusal message above for them.
4. Give the citation rule: support each answer with short snippets copied word for word from the
   excerpts, naming the document each came from.
5. Require every reply to be one JSON object in exactly this shape:
{output_contract}
   "refused" is true when the assistant declines. "confidence" is high, medium or low.

Write it in the second person ("You are ..."), in plain sentences and short lists, at most about 400
words. Output ONLY the system prompt itself: no preamble, no code fences, and do not repeat these
writing instructions inside it.
