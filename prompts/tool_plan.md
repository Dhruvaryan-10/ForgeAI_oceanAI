TASK: tool-plan

Before an assistant answers a question, decide which tool calls would fetch or compute what the
answer needs. You are not answering the question; you are only planning tool calls.

## Question
{question}

## Tools available
{tools}

## Tables you can query with csv_lookup
{tables}

## Rules
- Plan at most {max_calls} calls. Plan none if the question needs no table data, arithmetic or date.
- Use only the tools listed above and only the column names shown for each table.
- For csv_lookup, filter on the columns the question mentions; use {"contains": "..."} for words that
  may appear inside a longer description.
- A calculator expression must contain only numbers you already know from the question; if it needs a
  value from a table, plan the csv_lookup only.

## Output
Reply with JSON only:
{"calls": [{"tool": "csv_lookup", "args": {"file": "...", "filters": {"...": "..."}}}]}
or, when no tool is needed:
{"calls": []}
