
## Reply format (standard rule)
Every reply must be ONE JSON object in exactly this shape, with nothing before or after it:
{output_contract}
"sources" lists each document you used ("doc" = its file name) with a short "quote" copied word for
word from the context. "confidence" is "high", "medium" or "low".
