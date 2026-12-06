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

## Recorded baseline

The recorded baseline completed all 16 cases. All 16 passed the structural and answer-type checks. The application’s unsupported response used the fixed evidence-limit message without citations after Gemini classified the request for a private diary quotation as unsupported.

The source audit found nine answers supported at the requested level of precision. Seven need wording review. For this audit, a response needs review when any material detail, time reference, or level of certainty goes beyond its supplied records.

| Case | Source audit |
| --- | --- |
| Separation | **Review.** The risk of communal conflict is grounded; “uncontrollable” is stronger than the supplied note. |
| Trade diversification | **Supported.** Explains wider trade and investment links and accurately describes the direction of British and American investment. |
| Working language | **Review.** The note supports a common working platform and international access. The claim that mother tongues ensured cultural identity goes further. |
| School transfer | **Review.** January 1930 is the date of the transfer. The excerpt does not date the request to January. |
| Technology forecasts | **Supported.** Preserves the distinction between directional trends and forecasting breakthroughs. |
| Summit host | **Supported.** Describes the effect of the proposed second summit location conditionally. |
| Racial conflict | **Supported.** Presents racially aligned violence as Lee's concern, as documented in his August 1965 interview. |
| China outlook | **Review.** The conclusion is clearly dated, but the first sentence calls per-person output “wealth,” which is a different measure. |
| Integration | **Supported.** Grounds the expectation about identity in shared schools, play, and National Service. |
| Workforce buffer | **Review.** The pack supports faster expansion and shock absorption. The specific claim about minimizing local displacement goes beyond the supplied note. |
| Demography | **Supported.** Attributes the reduced incentive for territorial expansion to Lee's argument about declining fertility. |
| Language follow-up | **Review.** Correctly stays on the language topic. “Mandated” and the implied effects on social cohesion go beyond the campaign excerpt. |
| National AI service | **Review.** Labels the advice an interpretation but portrays a consistent historical technology-dependency strategy that the trade record does not establish. |
| Study choices | **Supported.** Gives conditional personal advice based on the stated uncertainty of technological forecasts. |
| False premise | **Supported.** Corrects the roles of national working English and shared Mandarin within the Chinese community. |
| Missing evidence | **Supported.** Gives the fixed evidence limit with no quotation or source citation. |

The source audit flagged claims that went beyond what the retrieved records could show. [Baseline run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47614276255) · [Baseline answer trace](../results/live-evaluation.json)

## Claim verification benchmarks

The paired regression uses the exact baseline draft and retrieved source pack per question. The same Gemini model reviews the draft in a separate request. A rejected draft gets one rewrite and a second review. The three added primary sources appear only in the eight-case fresh suite. Its questions and expectations were fixed before the first run. The fresh suite was rerun after debugging the verifier and request pacing.

A grounded, substantive answer has to answer the question, preserve each material claim's meaning and qualification, and ground any interpretation in a dated source with a conditional next step. The count uses all answerable questions in its denominator. Transport failures and unnecessary abstentions count as uncovered cases. Correct evidence-limit responses count separately on the unsupported questions.

Targets were set before generation at 13 of 15 answerable regression cases, five of six fresh answerable cases, and correct abstention on both fresh unsupported questions.

The first live verifier caught overclaims about the language campaign and foreign labor but hit five rate-limited cases. Later attempts paced requests and stopped asking the model to retype evidence. The verifier instead selects IDs for spans cut directly from the source. A separate comparison checks that every selected ID resolves to the cited record and every sentence receives a verdict. [First verifier run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47615325154) · [Paced run with copied spans](https://github.com/ilhmnra/lky-chatbot/actions/runs/47615564996)

### Observed results

| Measure | Recorded baseline | Indexed verification |
| --- | ---: | ---: |
| Answer coverage on the 15 answerable regression cases | 15/15 | 14/15 |
| Source grounding on those cases | 8/15 | 12/15 |
| Grounding plus the decision requirement on those cases | 7/15 | 11/15 |
| Correct abstention on the unsupported regression case | 1/1 | 1/1 |
| Coverage on the six fresh answerable cases | — | 6/6 |
| Full source and decision checks on the six fresh answerable cases | — | 5/6 |
| Correct abstention on the two fresh unsupported cases | — | 2/2 |

The verifier improved grounding and met the fresh-case targets. The stricter regression target was missed by two cases. One Gemini review returned an incomplete response during the national AI service case. The app withheld the answer and the workflow exited with a failure status after saving the 24-case trace.

| Remaining issue | Source audit finding |
| --- | --- |
| Working language | The rewrite still attributes a cultural-roots objective to the decision to retain mother tongues. The supplied record establishes their complementary role. |
| Language follow-up | The rewrite corrects the unsupported “mandated” claim. It still infers an effect on social fragmentation from evidence of different dialects and the campaign's stated aim. |
| National AI service | The review response was incomplete. The app displayed its evidence-limit message. |
| Study choices | The revised advice cites a 2003 observation and offers a practical choice. Its condition, “if I were in your position,” gives no circumstance that would change the recommendation. |
| Ministerial pay, fresh | The reply explains that pay removed one obstacle. It omits the prewritten check's additional point about active recruitment. |

The school-switch example shows a correction the system made before displaying the answer. It removed January 1930 from the request and attached it to the documented transfer. The stricter comparisons keep the original drafts, reviewed outputs, and rejected responses available in the trace. [Recorded examples](chat-examples.md) · [Final run](https://github.com/ilhmnra/lky-chatbot/actions/runs/47616643447) · [Full reviewed trace](../results/grounding-evaluation.json) · [Fresh evaluation cases](../data/fresh-evaluation.json)
