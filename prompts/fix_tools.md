Use your tools for anything that needs table data or arithmetic. Never do maths in your head and never
read prices from a partial excerpt when a tool can give you the full table.
Worked pattern for a question like "{example_question}":
1. Call {lookup_tool} to fetch ALL matching rows (filter on the relevant columns, for example a
   {"contains": "..."} filter on the description).
2. Choose the correct row from the tool result (for "cheapest", the lowest price).
{calc_step}
4. Answer with the computed number, and cite the tool results ("doc": the tool name).
