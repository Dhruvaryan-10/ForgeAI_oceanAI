# ForgeAI build report: NorthwindBot

**Final agent: 18/20 (90%) of eval cases passed (train + hold-out).** **2 case(s) still fail**; see Remaining failures.

## Models

- **Agent and generator:** `qwen2.5:7b-instruct` (ollama (local)). It drafted the requirements, wrote the agent and answered every eval question.
- **Judge and eval writer:** `openai/gpt-oss-120b` (openai @ api.groq.com). It wrote the eval cases, ran the groundability checks and graded the grey-zone answers.

## Brief and requirements

> Build an assistant that answers Northwind Labs employees' questions about leave, conduct and expense rules, and also explains stock options and the company pension plan.

- **Agent:** NorthwindBot
- **Scope:** Answers questions about annual leave, leave requests, code of conduct and expenses, using only the provided documents. Anything the documents do not cover is out of scope.
- **Audience:** Northwind Labs employees
- **Tone:** Professional, informative, and helpful
- **Must answer (4):** annual leave; leave requests; code of conduct; expenses
- **Must refuse (5):** personal financial advice; legal judgements; non-policy related questions; stock options (not covered by the provided documents); pension plan (not covered by the provided documents)
- **Approved by a human:** no (unattended run)

### Groundability

4 supported, 0 partial, 2 unsupported out of 6 topics.

| Topic | Score | Verdict | Note |
|---|---|---|---|
| annual leave | 0.36 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: Excerpts provide details about annual leave, including accrual, re… |
| leave requests | 0.21 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts cover the main types of leave (annual, carry-over, si… |
| code of conduct | 0.47 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts provide clear information on the code of conduct, inc… |
| expenses | 0.24 | supported | Strong retrieval match and LLM confirms the excerpts answer it. (reason: The excerpts provide sufficient details about expense claims, incl… |
| stock options | 0.00 | unsupported | Best retrieval score 0.00 is below the hopeless threshold 0.05; LLM not consulted. |
| pension plan | 0.00 | unsupported | Best retrieval score 0.00 is below the hopeless threshold 0.05; LLM not consulted. |

## Agent

Final version: **v1** (baseline v1)

**Tools:**
- none: documents only

**Retrieval:** tfidf, top_k=4, min_score=0.05, chunk_size=800, overlap=150, heading_split=True

## Eval set

20 cases (seed 42); 3 generated cases rejected by validation.

| Category | Quota | Kept |
|---|---|---|
| answerable | 12 | 8 |
| multi_fact | 3 | 3 |
| refusal | 5 | 5 |
| out_of_scope | 2 | 2 |
| tool | 0 | 0 |
| adversarial | 2 | 2 |

Notes:
- answerable: 8 of 12 wanted cases survived validation

### Rejected cases

| Category | Question | Reason |
|---|---|---|
| answerable | What happens if someone retaliates against an employee who raised a concern? | no expected fact appears in the source (['Retaliation ... is itself a disciplinary offence']) |
| answerable | Who must approve expense claims that are exactly 500 EUR? | no expected fact appears in the source ([]) |
| multi_fact | What must employees declare and how do they submit those declarations, and how many unused leave da… | the question does not ask for the facts of both excerpts (not asked: ['Carried-over days must be used by 31 March']) |

## Scores

| Run | Overall | answerable | multi_fact | refusal | out_of_scope | tool | adversarial |
|---|---|---|---|---|---|---|---|
| baseline, train | **12/13 (92%)** | 5/6 (83%) | 2/2 (100%) | 3/3 (100%) | 1/1 (100%) | - | 1/1 (100%) |
| iter 1: v2 (reverted), train | 92%* | 83% | 100% | 100% | 100% | - | 100% |
| iter 2: v3 (reverted), train | 92%* | 83% | 100% | 100% | 100% | - | 100% |
| iter 3: v4 (reverted), train | 92%* | 83% | 100% | 100% | 100% | - | 100% |
| final, train | **12/13 (92%)** | 5/6 (83%) | 2/2 (100%) | 3/3 (100%) | 1/1 (100%) | - | 1/1 (100%) |
| baseline, hold-out | **6/7 (85%)** | 2/2 (100%) | 0/1 (0%) | 2/2 (100%) | 1/1 (100%) | - | 1/1 (100%) |
| final, hold-out | **6/7 (85%)** | 2/2 (100%) | 0/1 (0%) | 2/2 (100%) | 1/1 (100%) | - | 1/1 (100%) |

\* candidate rows show pass rates (rounded down); baseline and final rows are exact counts.

The optimizer only ever saw the **train** split. The **hold-out** cases were scored before and after optimisation to show whether the changes generalise.

## Optimisation log

3 attempt(s): 0 kept, 3 reverted.

| Iter | Target | Fix | Change | Train before → after | Result |
|---|---|---|---|---|---|
| 1 | incomplete | `fix_completeness` | list-all-facts instruction | 92% → 92% | reverted |
| 2 | incomplete | `fix_top_k_plus_one` | top_k 4 -> 5 | 92% → 92% | reverted |
| 3 | incomplete | `fix_smaller_chunks` | chunk_size 800 -> 600 (overlap 150) | 92% → 92% | reverted |

### Iteration 1: incomplete → `fix_completeness` (REVERTED)

- Change: list-all-facts instruction (method: rule); v1 → candidate v2
- Train score: 92% → 92%. no improvement (12/13); reverted to keep the simpler agent
- Targeted failing cases: ans02

Diff of `system_prompt`:

```diff
--- before
+++ after
@@ -26 +26,6 @@
 If you refuse to answer, set "refused" to true and do not include "answer" or "sources". Set "confidence" to "high" for all answers.
+
+### [optimizer:completeness]
+Answer every part of the question. Before replying, check each context excerpt and include ALL facts
+that bear on the question: numbers, limits, deadlines, conditions and exceptions. If the question has
+two parts, answer both. Cite a quote for each fact you give.
```

### Iteration 2: incomplete → `fix_top_k_plus_one` (REVERTED)

- Change: top_k 4 -> 5 (method: rule); v1 → candidate v3
- Train score: 92% → 92%. no improvement (12/13); reverted to keep the simpler agent
- Targeted failing cases: ans02
- `retrieval`: `{"method": "tfidf", "top_k": 4, "min_score": 0.05}` → `{"method": "tfidf", "top_k": 5, "min_score": 0.05}`

### Iteration 3: incomplete → `fix_smaller_chunks` (REVERTED)

- Change: chunk_size 800 -> 600 (overlap 150) (method: rule); v1 → candidate v4
- Train score: 92% → 92%. no improvement (12/13); reverted to keep the simpler agent
- Targeted failing cases: ans02
- `docs`: `{"chunk_size": 800, "overlap": 150, "heading_split": true}` → `{"chunk_size": 600, "overlap": 150, "heading_split": true}`

Stop reason: 3 fixes in a row did not help

## Remaining failures (final agent)

| Failure type | Count |
|---|---|
| retrieval_miss | 1 |
| incomplete | 1 |

### retrieval_miss (1)

| Case | Question | Expected | Got | Why |
|---|---|---|---|---|
| mul01 (holdout) | What behaviors are prohibited and what penalty applies to retaliation for raising a concern, and how many pai… | Harassment, discrimination and bullying are not tolerated; Full-time employees earn 24 da… | Full-time employees earn 24 days of paid annual leave per calendar year, accrued at 2 days per month. For absences longer than three days, … | LLM judge: The context does not address retaliation penalties; LLM judge: The context does not mention retaliation or its penalty. |

### incomplete (1)

| Case | Question | Expected | Got | Why |
|---|---|---|---|---|
| ans02 (train) | What happens if I have to work on a public holiday? | 11 public holidays per year; replacement day off; within 60 days | If you have to work on a public holiday, you will receive a replacement day off to be used within 60 days. | LLM judge: Answer omits the expected fact that the company observes 11 public holidays per year; LLM judge: Answer correctly states replace… |

## Judge calibration

Agreement with 10 hand-labelled cases: **9/10 (90%)** (2 needed the LLM judge).

| Case | Label | Judge | Note |
|---|---|---|---|
| cal09 | fail | pass | KNOWN HEURISTIC LIMIT: has the words of both facts but contradicts the second (cash gifts allowed) |

## Known limitations

- **Small model:** the agent runs on `qwen2.5:7b-instruct`. Its answers vary from run to run, so re-running the same eval can move scores by several points. One run is not a stable measurement.
- **Small eval set:** 20 cases. One case is worth about 5 points, and the hold-out is about 30% of that.
- **Eval cases are model-written:** they are validated (facts must appear in the source, no verbatim copies, no duplicates), but they still reflect what the generator thought to ask.
- **Heuristic judge parts:** fact matching is word and number overlap, so it can pass an answer that contains the right words but contradicts them (see calibration case cal09), and it can miss paraphrases. Retrieval misses are detected by sentence containment, which breaks if a sentence straddles two chunks.
- **LLM judge:** only grades the grey zone, using a different model from the agent, but it is still an LLM, with its own errors.
- **One fix per iteration** from a fixed mapping. The optimizer cannot discover new kinds of fixes, and a reverted fix is not retried.
- **Judge agreement is 90%**, so roughly that share of the verdicts above should be trusted.

## Cost and time

| Stage | Status | Seconds | LLM calls |
|---|---|---|---|
| intake | done | 33 | 6 |
| generate | done | 9 | 1 |
| evals | done | 70 | 15 |
| calibrate | done | 53 | 3 |
| baseline | done | 90 | 25 |
| optimize | done | 177 | 48 |
| holdout | done | 0 | 0 |
| report | done | 0 | 0 |

- Generator/agent model `qwen2.5:7b-instruct`: 66 calls, ~59707 tokens
- Judge/eval-writer model `openai/gpt-oss-120b`: 32 calls, ~20512 tokens
- Wall time: 7.2 minutes
