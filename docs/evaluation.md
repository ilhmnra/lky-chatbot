# Answer evaluation

The same 16 questions were sent through the complete retrieval and generation path for each prompt revision. The harness checks answer type and citation IDs. The source audit checks a different property. A paragraph must be supported by the cited evidence at the same scope and level of certainty, and any new application must be marked as an interpretation.

## What the first run exposed

Gemini 3.1 Flash-Lite returned a valid structured answer for all 16 questions and chose the expected answer type in all 16. Reading the answers exposed several cases where those automatic checks were insufficient.

| Case | What needed correction |
| --- | --- |
| Racial conflict | The answer made conflict inevitable. The 1965 interview describes Lee's concern about what would happen if conflict broke out and gives a more conditional account. |
| Summit host | The answer described many participants as already anxious. Lee discussed a prospective change in the summit's center of gravity and how some countries might react. |
| China outlook | The answer equated per-person output with individual wealth and made the dated outlook sound inevitable. |
| Modern AI service | The answer introduced an unsupported motive for historical diversification and added a citation whose relevance to the analogy was unclear. |

The first revision explicitly asked the model to preserve scope and uncertainty. It still misread the language follow-up as new advice and attached citations to an insufficient-evidence response. The validator rejected that malformed response. The next revision shortened the requested answer and made the source and question checks specific to each answer type.

The [initial Flash-Lite run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47613722936), [initial answer trace](../results/initial-live-evaluation.json), and [intermediate run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47613956111) record those observations. These repeated answer runs are a prompt regression exercise on the same questions. The retrieval holdout measures a separate comparison between BM25 and hybrid retrieval.
