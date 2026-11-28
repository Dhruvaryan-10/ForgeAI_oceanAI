Your reply must be exactly ONE JSON object, nothing before or after it, with these keys:
"answer" (string), "sources" (list of {"doc": string, "quote": string}), "refused" (true or false),
"confidence" ("high", "medium" or "low"). To call a tool, reply only {"tool": "<name>", "args": {...}}.
Never write prose outside the JSON, never wrap it in code fences, never leave a key out.
