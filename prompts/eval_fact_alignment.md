TASK: eval-fact-alignment

A test question comes with a list of facts that a complete answer is expected to contain. Some facts may
not actually be asked for by the question (they were taken from the same passage but answer something
else). Decide, for each fact, whether a careful reader would say the question asks for it.

## Question
{question}

## Expected facts
{facts}

## Output
List the numbers of the facts the question DOES ask for. Reply with JSON only:
{"asked": [1, 2]}
