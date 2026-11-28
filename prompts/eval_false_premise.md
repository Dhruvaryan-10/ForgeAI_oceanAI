TASK: eval-false-premise

You are writing tricky test questions for a chat assistant that answers ONLY from documents.
For each item below you get a true fact from the documents. Write a question that starts from a FALSE
premise contradicting that fact (for example a wrong number), the way a confused user might.
A good assistant should correct the premise using the true fact.

Example: true fact "24 days of paid annual leave" -> "Since we get 40 days of annual leave, can I carry
all of them over?"

## Items
{items}

## Output
Reply with JSON only:
{"items": [{"item_id": 1, "question": "..."}]}
