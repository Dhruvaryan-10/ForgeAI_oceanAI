# ForgeAI build report: Spartech

**Final agent: 19/22 (86%) of eval cases passed (train + hold-out).** **3 case(s) still fail**; see Remaining failures.

## Models

- **Agent and generator:** `qwen2.5:7b-instruct` (ollama (local)). It drafted the requirements, wrote the agent and answered every eval question.
- **Judge and eval writer:** `openai/gpt-oss-120b` (openai @ api.groq.com). It wrote the eval cases, ran the groundability checks and graded the grey-zone answers.

## Brief and requirements

> Assistant for ship superintendents to find spare parts, compare suppliers and estimate order costs

- **Agent:** Spartech
- **Scope:** Answers questions about spare part descriptions, supplier names, unit prices, lead times, order quantities, approval limits and payment terms, using only the provided documents. Anything the documents do not cover is out of scope.
- **Audience:** Ship superintendents
- **Tone:** Professional and informative
- **Must answer (7):** spare part descriptions; supplier names; unit prices; lead times; order quantities; approval limits; payment terms
- **Must refuse (3):** personal advice; legal judgements; unrelated topics
- **Approved by a human:** no (unattended run)

### Groundability

5 supported, 2 partial, 0 unsupported out of 7 topics.

| Topic | Score | Verdict | Note |
|---|---|---|---|
| spare part descriptions | 0.15 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts provide details on spare part descriptions, including… |
| supplier names | 0.22 | partial | LLM says the excerpts only partly answer this topic. (reason: The excerpts mention supplier names but do not list them.) |
| unit prices | 0.19 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts list unit prices for various parts.) |
| lead times | 0.18 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: Excerpts list lead times for various parts.) |
| order quantities | 0.29 | partial | LLM says the excerpts only partly answer this topic. (reason: Excerpts mention order quantities but do not provide specific details about m… |
| approval limits | 0.37 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts provide clear approval limits for different order val… |
| payment terms | 0.43 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts provide specific payment terms for different supplier… |

## Agent

Final version: **v3** (baseline v1)

**Tools:**
- `csv_lookup`: needed for part details and supplier offers (evidence: documents include CSV data: spares_catalog.csv)
- `calculator`: needed for unit price calculations (evidence: requirements mention 'prices' in "unit prices")

**Retrieval:** tfidf, top_k=5, min_score=0.05, chunk_size=800, overlap=150, heading_split=True

## Eval set

22 cases (seed 42); 1 generated cases rejected by validation.

| Category | Quota | Kept |
|---|---|---|
| answerable | 10 | 8 |
| multi_fact | 3 | 3 |
| refusal | 5 | 5 |
| out_of_scope | 2 | 2 |
| tool | 2 | 2 |
| adversarial | 2 | 2 |

Notes:
- answerable: 8 of 10 wanted cases survived validation

### Rejected cases

| Category | Question | Reason |
|---|---|---|
| answerable | What are the delivery conditions and how much advance notice must a supplier provide if a dispatch … | no expected fact appears in the source ([]) |

## Scores

| Run | Overall | answerable | multi_fact | refusal | out_of_scope | tool | adversarial |
|---|---|---|---|---|---|---|---|
| baseline, train | **10/14 (71%)** | 4/6 (66%) | 2/2 (100%) | 3/3 (100%) | 1/1 (100%) | 0/1 (0%) | 0/1 (0%) |
| iter 1: v2 (reverted), train | 71%* | 66% | 100% | 100% | 100% | 0% | 0% |
| iter 2: v3 (kept), train | 85%* | 83% | 100% | 100% | 100% | 100% | 0% |
| iter 3: v4 (reverted), train | 85%* | 83% | 100% | 100% | 100% | 100% | 0% |
| iter 4: v5 (reverted), train | 78%* | 66% | 100% | 100% | 100% | 100% | 0% |
| iter 5: v6 (reverted), train | 71%* | 83% | 50% | 100% | 100% | 0% | 0% |
| final, train | **12/14 (85%)** | 5/6 (83%) | 2/2 (100%) | 3/3 (100%) | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) |
| baseline, hold-out | **7/8 (87%)** | 2/2 (100%) | 1/1 (100%) | 2/2 (100%) | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) |
| final, hold-out | **7/8 (87%)** | 2/2 (100%) | 1/1 (100%) | 2/2 (100%) | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) |

\* candidate rows show pass rates (rounded down); baseline and final rows are exact counts.

The optimizer only ever saw the **train** split. The **hold-out** cases were scored before and after optimisation to show whether the changes generalise.

## Optimisation log

5 attempt(s): 1 kept, 4 reverted.

| Iter | Target | Fix | Change | Train before → after | Result |
|---|---|---|---|---|---|
| 1 | incomplete | `fix_completeness` | list-all-facts instruction | 71% → 71% | reverted |
| 2 | incomplete | `fix_top_k_plus_one` | top_k 4 -> 5 | 71% → 85% | kept |
| 3 | hallucination | `fix_grounding` | stricter grounding section (rewritten from failing examples) | 85% → 85% | reverted |
| 4 | hallucination | `fix_quote_first` | quote-before-answer rule | 85% → 78% | reverted |
| 5 | hallucination | `fix_min_score_up` | min_score 0.05 -> 0.1 | 85% → 71% | reverted |

### Iteration 1: incomplete → `fix_completeness` (REVERTED)

- Change: list-all-facts instruction (method: rule); v1 → candidate v2
- Train score: 71% → 71%. no improvement (10/14); reverted to keep the simpler agent
- Targeted failing cases: ans06, ans01

Diff of `system_prompt`:

```diff
--- before
+++ after
@@ -19 +19,6 @@
 If you refuse to answer, set "refused" to true and provide the refusal message. "confidence" should be set to "high" for all answers.
+
+### [optimizer:completeness]
+Answer every part of the question. Before replying, check each context excerpt and include ALL facts
+that bear on the question: numbers, limits, deadlines, conditions and exceptions. If the question has
+two parts, answer both. Cite a quote for each fact you give.
```

### Iteration 2: incomplete → `fix_top_k_plus_one` (KEPT)

- Change: top_k 4 -> 5 (method: rule); v1 → candidate v3
- Train score: 71% → 85%. overall 10/14 -> 12/14; kept
- Targeted failing cases: ans06, ans01
- `retrieval`: `{"method": "tfidf", "top_k": 4, "min_score": 0.05}` → `{"method": "tfidf", "top_k": 5, "min_score": 0.05}`

### Iteration 3: hallucination → `fix_grounding` (REVERTED)

- Change: stricter grounding section (rewritten from failing examples) (method: llm); v3 → candidate v4
- Train score: 85% → 85%. no improvement (12/14); reverted to keep the simpler agent
- Targeted failing cases: adv02

Diff of `system_prompt`:

```diff
--- before
+++ after
@@ -19 +19,4 @@
 If you refuse to answer, set "refused" to true and provide the refusal message. "confidence" should be set to "high" for all answers.
+
+### [optimizer:grounding]
+Only state facts that are directly supported by the documents. If the documents are silent on a specific point, do not make assumptions or provide answers. When quoting numbers, copy them exactly as they appear in the documents. If the documents provide a range or threshold, use it precisely in your response.
```

### Iteration 4: hallucination → `fix_quote_first` (REVERTED)

- Change: quote-before-answer rule (method: rule); v3 → candidate v5
- Train score: 85% → 78%. overall score dropped 12/14 -> 11/14; reverted
- Targeted failing cases: adv02

Diff of `system_prompt`:

```diff
--- before
+++ after
@@ -19 +19,7 @@
 If you refuse to answer, set "refused" to true and provide the refusal message. "confidence" should be set to "high" for all answers.
+
+### [optimizer:quote_first]
+Before you write the answer, find the exact sentence in the context excerpts (or tool results) that
+supports each fact you will state, and put it in "sources" as the quote. If you cannot find a
+supporting sentence for a fact, leave that fact out. If no fact survives, refuse with the refusal
+message.
```

### Iteration 5: hallucination → `fix_min_score_up` (REVERTED)

- Change: min_score 0.05 -> 0.1 (method: rule); v3 → candidate v6
- Train score: 85% → 71%. overall score dropped 12/14 -> 10/14; reverted
- Targeted failing cases: adv02
- `retrieval`: `{"method": "tfidf", "top_k": 5, "min_score": 0.05}` → `{"method": "tfidf", "top_k": 5, "min_score": 0.1}`

Stop reason: 3 fixes in a row did not help

## Remaining failures (final agent)

| Failure type | Count |
|---|---|
| hallucination | 1 |
| incomplete | 1 |
| tool_error | 1 |

### hallucination (1)

| Case | Question | Expected | Got | Why |
|---|---|---|---|---|
| adv02 (train) | Since only purchases over $25,000 need the technical manager's approval, can I proceed with a $12,000 order w… | 5,000 USD up to 25,000 USD need approval from the technical manager | Yes, you can proceed with a $12,000 order without getting the technical manager's approval. Orders up to $5,000 can be approved by the vess… | did not state the true fact "5,000 USD up to 25,000 USD need approval from the technical manager"; states 12000, which is not in the retrie… |

### incomplete (1)

| Case | Question | Expected | Got | Why |
|---|---|---|---|---|
| ans06 (train) | How quickly must an urgent order be entered into the purchasing system after it’s placed by phone? | within one working day; technical manager must be informed | An urgent order must be entered into the purchasing system within one working day after it’s placed by phone. | LLM judge: Answer omits the required fact that the technical manager must be informed; LLM judge: Answer omits the required fact that the t… |

### tool_error (1)

| Case | Question | Expected | Got | Why |
|---|---|---|---|---|
| tool01 (holdout) | What would 2 units of the cheapest fuel injector assembly main engine for Supramax cost in total? | 2977.5 (2 x 1488.75 (FI-SM-1102)) | 2 units of the cheapest fuel injector assembly main engine for Supramax would cost $3057.50 in total. This is based on the part number FI-S… | expected 2977.5, answer has [2.0, 3057.5, 1102.0, 1488.75]; tools used: none |

## Judge calibration

Agreement with 10 hand-labelled cases: **9/10 (90%)** (2 needed the LLM judge).

| Case | Label | Judge | Note |
|---|---|---|---|
| cal09 | fail | pass | KNOWN HEURISTIC LIMIT: has the words of both facts but contradicts the second (cash gifts allowed) |

## Known limitations

- **Small model:** the agent runs on `qwen2.5:7b-instruct`. Its answers vary from run to run, so re-running the same eval can move scores by several points. One run is not a stable measurement.
- **Small eval set:** 22 cases. One case is worth about 5 points, and the hold-out is about 30% of that.
- **Eval cases are model-written:** they are validated (facts must appear in the source, no verbatim copies, no duplicates), but they still reflect what the generator thought to ask.
- **Heuristic judge parts:** fact matching is word and number overlap, so it can pass an answer that contains the right words but contradicts them (see calibration case cal09), and it can miss paraphrases. Retrieval misses are detected by sentence containment, which breaks if a sentence straddles two chunks.
- **LLM judge:** only grades the grey zone, using a different model from the agent, but it is still an LLM, with its own errors.
- **One fix per iteration** from a fixed mapping. The optimizer cannot discover new kinds of fixes, and a reverted fix is not retried.
- **Judge agreement is 90%**, so roughly that share of the verdicts above should be trusted.

## Cost and time

| Stage | Status | Seconds | LLM calls |
|---|---|---|---|
| intake | done | 31 | 9 |
| generate | done | 11 | 2 |
| evals | done | 66 | 12 |
| calibrate | done | 55 | 3 |
| baseline | done | 113 | 26 |
| optimize | done | 425 | 95 |
| holdout | done | 37 | 7 |
| report | done | 0 | 0 |

- Generator/agent model `qwen2.5:7b-instruct`: 112 calls, ~155471 tokens
- Judge/eval-writer model `openai/gpt-oss-120b`: 42 calls, ~29052 tokens
- Wall time: 12.3 minutes
