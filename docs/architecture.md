# Architecture and evaluation

~~~mermaid
flowchart LR
    Q["Question and prior user questions"] --> R["BM25 and local BGE search"]
    S["Dated primary-source records"] --> R
    R --> F["Reciprocal rank fusion"]
    F --> G["Top five records and Gemini JSON response"]
    G --> V["Validate answer type and source IDs"]
    V --> A["First-person answer and source notes"]
~~~

## Design decisions

| Component | Decision |
| --- | --- |
| Evidence | Each curated passage records a stable ID, source type, title, publisher, date, locator, and URL. The editorial note paraphrases the surrounding context. A separate field preserves the original excerpt when included. |
| Retrieval | BM25 preserves names and exact wording. BGE Small English matches semantic paraphrases. Reciprocal rank fusion combines ranks with a constant of 60. Five records fit comfortably in the prompt. |
| Follow-ups | A referential question such as “What about…” also searches the immediately preceding question. Both earlier prompts can clarify the model's context. Historical claims still require source evidence. |
| Generation | Gemini 3.1 Flash-Lite returns a typed answer and source IDs for each paragraph. The user payload uses `question`, `previous_questions`, and `sources`. The model's structured output includes an angle and one or two cited paragraphs, or one evidence-limit response. |
| Validation | Python rejects unknown or unretrieved citation IDs, raw model-generated URLs, invalid answer types, and missing citations. The UI attaches metadata from the source catalog. For an insufficient-evidence decision, the program renders fixed wording to avoid adding unsupported details. Valid IDs show provenance. The source audit checks semantic support. |
| Failure | Without a key the UI offers replay. An unavailable model shows an explicit error, and invalid citations prevent that generated answer from appearing. Transient provider failures receive bounded retries. |

## Retrieval benchmark

The 16 cases contain six retrieval-selection questions and ten holdout questions. Nine holdout cases have labeled relevant records. The remaining case requests an invented private quotation and is scored in the answer evaluation only. Recall@5 measures the fraction of all labeled sources found. MRR@5 measures how early the first labeled source appears.

| Split | BM25 recall@5 | Hybrid recall@5 | BM25 MRR@5 | Hybrid MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| Selection, six scored cases | .833 | 1.000 | .833 | .889 |
| Holdout, nine scored cases | .889 | 1.000 | .759 | .787 |

I chose hybrid on the selection set. On the holdout set it recovered every labeled source and slightly improved the average first-hit rank. The answer review separately measures how Gemini uses the retrieved evidence.

The selection case about Lee's childhood school transfer illustrates the trade-off. Exact vocabulary was sparse because the question asks to “change schools,” while the source note describes moving to Telok Kurau English School. The published results preserve the top-five IDs for both methods so the difference is inspectable. [Source record and ranked output](../results/retrieval.json)

## Answer review

The live runner records the exact questions, the selected retrieval method, the returned paragraphs and their source IDs, and hashes of the prompt and corpus. Automated angle matching checks the declared type. A separate human-readable audit compares each paragraph to its cited evidence and checks that the answer handles the case-specific premise or boundary. Results from this small benchmark describe the submitted run.

[Answer audit](evaluation.md) · [Live answer trace](../results/live-evaluation.json)
