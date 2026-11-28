TASK: eval-answerable

You are writing test questions for a chat assistant that answers ONLY from documents.
The assistant serves: {audience}

Below are numbered excerpts from the documents. For EACH excerpt, write one question that a real user
might ask and that the excerpt answers, plus the facts a correct answer must contain.

Rules:
- Ask in the user's own words. Do NOT copy a sentence from the excerpt and turn it into a question.
- "expected_facts": 1 to 3 short phrases (at most 8 words each) copied EXACTLY, character for character,
  from the excerpt. Prefer numbers, limits, deadlines and names.
- The question must be answerable from that one excerpt alone.
- Ask about something different from these existing questions: {avoid}

## Excerpts
{excerpts}

## Output
Reply with JSON only:
{"items": [{"excerpt_id": 1, "question": "...", "expected_facts": ["...", "..."]}]}
