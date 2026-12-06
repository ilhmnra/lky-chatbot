# Architecture and evaluation

~~~mermaid
flowchart LR
    Q["Question and prior user questions"] --> R["BM25 and local BGE search"]
    S["Dated primary-source records"] --> R
    R --> F["Reciprocal rank fusion"]
    F --> G["Top five records and Gemini draft"]
    G --> V["Independently review every numbered sentence"]
    V --> P["Check source IDs, coverage, and exact evidence spans"]
    P -->|Pass| A["First-person answer and source notes"]
    P -->|Repairable failure| W["One rewrite from the editor's feedback"]
    W --> V
    P -->|Unresolved failure| U["Evidence-limit response"]
~~~

## Design decisions

| Component | Decision |
| --- | --- |
| Evidence | Each curated passage records a stable ID, source type, title, publisher, date, locator, and URL. The editorial note paraphrases the surrounding context. A separate field preserves the original excerpt when included. |
| Retrieval | BM25 preserves names and exact wording. BGE Small English matches semantic paraphrases. Reciprocal rank fusion combines ranks with a constant of 60. Five records fit comfortably in the prompt. |
| Follow-ups | A referential question such as “What about…” also searches the immediately preceding question. Both earlier prompts can clarify the model's context. Historical claims still require source evidence. |
| Generation | Gemini 3.1 Flash-Lite returns a typed answer and source IDs for each paragraph. The user payload uses `question`, `previous_questions`, and `sources`. The model's structured output includes an angle and one or two cited paragraphs, or one evidence-limit response. |
| Validation | Python rejects unknown or unretrieved citation IDs, raw model-generated URLs, invalid answer types, and missing citations. The UI attaches metadata from the source catalog. For an insufficient-evidence decision, the program renders fixed wording to avoid adding unsupported details. Valid IDs show provenance. The source audit checks semantic support. |
| Source review | A separate request checks every clause in each numbered sentence. The reviewer selects passage IDs for exact spans from the cited records. Python checks coverage, IDs, and the underlying text. It also checks dated observations in interpretations and flags selected shifts in metric, official action, and request dates. The model judges whether the passages support the surrounding claims. |
| Revision | After a failed check, Gemini gets one rewrite using the flagged wording and the original evidence. A separate request reviews the rewrite. An invalid or unavailable review and an unresolved revision withhold the draft. |
| Failure | Without a key the UI offers replay. Transient provider failures receive bounded retries. A verifier outage is recorded separately from an evidence-based abstention. |

## Retrieval benchmark

The 16 cases contain six retrieval-selection questions and ten holdout questions. Nine holdout cases have labeled relevant records. The remaining case requests an invented private quotation and is scored in the answer evaluation only. Recall@5 measures the fraction of all labeled sources found. MRR@5 measures how early the first labeled source appears.

| Split | BM25 recall@5 | Hybrid recall@5 | BM25 MRR@5 | Hybrid MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| Selection, six scored cases | .833 | 1.000 | .833 | .889 |
| Holdout, nine scored cases | .889 | 1.000 | .759 | .787 |

I chose hybrid on the selection set. On the holdout set it recovered every labeled source and slightly improved the average first-hit rank. The answer review separately measures how Gemini uses the retrieved evidence.

The selection case about Lee's childhood school transfer illustrates the trade-off. Exact vocabulary was sparse because the question asks to “change schools,” while the source note describes moving to Telok Kurau English School. The published results preserve the top-five IDs for both methods so the difference is inspectable. [Source record and ranked output](../results/retrieval.json)

## Answer review

For the paired regression, the runner takes the original 16 questions' saved drafts and exact retrieved source packs from the previous evaluation. It uses the same Gemini model to review them. This isolates the effect of the verifier and the one allowed rewrite. Eight fresh cases run through the full pipeline using the expanded corpus and the updated interpretation prompt. Their expectations were recorded before generation.

The runner records prompts and corpus hashes, the original candidate, verdicts, evidence spans, any revision, the delivered response, and elapsed time. The answer audit separately checks substantive coverage and historical precision against the source. The audit retains unanswered questions in the denominator.

[Answer audit](evaluation.md) · [24-case trace](../results/grounding-evaluation.json) · [Baseline answer trace](../results/live-evaluation.json) · [Generation prompt](../prompts/chat-system.txt) · [Verifier prompt](../prompts/verify-system.txt)
