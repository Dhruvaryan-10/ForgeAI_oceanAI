TASK: eval-multi

You are writing test questions for a chat assistant that answers ONLY from documents.
The assistant serves: {audience}

Below are numbered PAIRS of excerpts (A and B). For each pair:
1. FIRST pick the facts: "facts_a" = 1 or 2 short phrases (at most 8 words each) copied EXACTLY,
   character for character, from excerpt A; "facts_b" = the same from excerpt B.
2. THEN write one question that asks for exactly those facts and nothing else, so a complete answer
   states every picked fact and needs no other fact. Every picked fact must answer some part of the
   question.

Ask naturally, as a user would. Do not copy sentences from the excerpts into the question.

## Pairs
{pairs}

## Output
Reply with JSON only:
{"items": [{"pair_id": 1, "facts_a": ["..."], "facts_b": ["..."], "question": "..."}]}
