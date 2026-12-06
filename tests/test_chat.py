import unittest

from lky_chat.chat import Chat, ChatUnavailable, INSUFFICIENT_TEXT, validate_answer
from lky_chat.evaluate import load_cases, measure
from lky_chat.grounding import precision_issue
from lky_chat.retrieval import SourceIndex, load_sources, search_query


class StubModel:
    def __init__(self, response):
        self.response = response
        self.payload = None

    def generate(self, system, payload, **kwargs):
        self.payload = payload
        return self.response


class ScriptedModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def generate(self, system, payload, **kwargs):
        self.requests.append(payload)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = load_sources()
        cls.index = SourceIndex(cls.documents)

    def test_corpus_and_evaluation_reference_valid_records(self):
        kinds = {item["kind"] for item in self.documents}
        self.assertTrue({"speech", "memoir", "article"}.issubset(kinds))
        cases = load_cases()
        self.assertEqual(len(cases), 16)
        fresh = load_cases("fresh")
        self.assertEqual(len(fresh), 8)
        self.assertTrue({case["id"] for case in cases}.isdisjoint(case["id"] for case in fresh))
        self.assertEqual(sum(case["angle"] == "insufficient" for case in fresh), 2)
        self.assertEqual(len({case["id"] for case in cases}), len(cases))
        self.assertTrue(all(set(case["expected"]) <= self.index.documents.keys() for case in cases + fresh))

    def test_follow_up_and_topic_switch(self):
        previous = ["Why did you pick English as our working language?"]
        self.assertIn(previous[0], search_query("What about within the Chinese community?", previous))
        question = "Why did foreign workers matter?"
        self.assertEqual(search_query(question, previous), question)

    def test_original_source_metadata_is_used_for_valid_citation(self):
        model = StubModel({"angle": "documented", "points": [
            {"text": "English linked us to a wider world.", "source_ids": ["working-language"]}
        ]})
        question = "Why keep English as the working language?"
        result = Chat(self.index, model, "bm25", verify=False).answer(question)
        self.assertEqual(model.payload["question"], question)
        self.assertEqual([row["id"] for row in result["sources"]], ["working-language"])
        self.assertTrue(result["sources"][0]["url"].startswith("https://www.pmo.gov.sg/"))

    def test_fabricated_and_out_of_pack_citations_are_blocked(self):
        for key in ("invented-source", "population"):
            with self.subTest(key=key):
                model = StubModel({"angle": "documented", "points": [
                    {"text": "This answer carries a misplaced citation.", "source_ids": [key]}
                ]})
                with self.assertRaises(ChatUnavailable):
                    Chat(self.index, model, "bm25").answer("English working language mother tongues")

    def test_url_and_malformed_citations_are_blocked(self):
        for point in (
            {"text": "See https://example.com for proof.", "source_ids": ["trade"]},
            {"text": "Here is a purported fact.", "source_ids": [["trade"]]},
            {"text": "Here is an unsupported fact.", "source_ids": []},
        ):
            with self.subTest(point=point), self.assertRaises(ValueError):
                validate_answer({"angle": "documented", "points": [point]}, self.documents)

    def test_empty_results_do_not_call_model(self):
        model = StubModel(None)
        result = Chat(self.index, model, "bm25").answer("xyzzyspoon")
        self.assertEqual(result["angle"], "insufficient")
        self.assertIsNone(model.payload)

    def test_insufficient_rejects_a_citation(self):
        with self.assertRaises(ValueError):
            validate_answer({"angle": "insufficient", "points": [
                {"text": "I cannot support a verbatim quote.", "source_ids": ["trade"]}
            ]}, self.documents)

    def test_insufficient_does_not_relay_an_unverified_explanation(self):
        model = StubModel({"angle": "insufficient", "points": [
            {"text": "I never wrote a diary during the separation.", "source_ids": []}
        ]})
        result = Chat(self.index, model, "bm25").answer("Did you write a diary during the separation?")
        self.assertEqual(result["points"], [{"text": INSUFFICIENT_TEXT, "source_ids": []}])
        self.assertFalse(result["sources"])

    def test_sizes_history_and_queries(self):
        chat = Chat(self.index, StubModel(None), "bm25")
        for question, history in ((" ", []), ("a" * 601, []), ("hello", [1]), ("hello", ["x"] * 3)):
            with self.subTest(question=question[:10], history=history), self.assertRaises(ValueError):
                chat.answer(question, history)

    def test_metrics_distinguish_partial_recall_from_first_relevant_rank(self):
        self.assertEqual(measure(["c", "a", "d"], ["a", "b"]), {"recall": 0.5, "mrr": 0.5})
        self.assertIsNone(measure(["a"], []))


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.documents = load_sources()
        self.index = SourceIndex(self.documents)
        self.source = next(record for record in self.documents if record["id"] == "working-language")
        self.question = "Why keep English as the working language?"
        self.good = self.draft("English offered a common language.")
        self.bad = self.draft("English alone guaranteed Singapore's survival.")

    def draft(self, text):
        return {"angle": "documented", "points": [{"text": text, "source_ids": [self.source["id"]]}]}

    def review(self, verdict="supported", *, span_id="quote", unit=1):
        return {"checks": [{"unit": unit, "verdict": verdict, "reason": "Check the language passage.",
                            "evidence": [{"source_id": self.source["id"], "span_id": span_id}]}]}

    def test_rewrite_is_checked_in_a_second_request(self):
        model = ScriptedModel(self.bad, self.review("overstates"), self.good, self.review())
        trace = {}
        result = Chat(self.index, model, "bm25").answer(self.question, trace=trace)
        self.assertEqual(result["grounding_status"], "revised_and_reviewed")
        self.assertEqual(result["points"], self.good["points"])
        self.assertEqual(result["evidence"], [{
            "source_id": self.source["id"], "field": "quote", "span": self.source["quote"], "span_id": "quote",
        }])
        self.assertEqual(len(model.requests), 4)
        self.assertIn("revision_context", model.requests[2])
        self.assertNotIn("revision_context", model.requests[-1])
        self.assertEqual(trace["reviews"][0]["checks"][0]["verdict"], "overstates")

    def test_second_failure_does_not_show_any_unchecked_rewrite(self):
        model = ScriptedModel(self.bad, self.review("overstates"), self.good, self.review("overstates"))
        result = Chat(self.index, model, "bm25").answer(self.question)
        self.assertEqual(result["grounding_status"], "unsupported_after_review")
        self.assertEqual(result["points"], [{"text": INSUFFICIENT_TEXT, "source_ids": []}])
        self.assertEqual(len(model.requests), 4)

    def test_fake_evidence_or_missing_sentence_fails_closed(self):
        for draft, review in (
            (self.good, self.review(span_id="invented-passage")),
            (self.draft("English offered a common language. This guaranteed future prosperity."), self.review()),
            (self.good, self.review(unit=2)),
        ):
            with self.subTest(review=review, draft=draft):
                result = Chat(self.index, ScriptedModel(draft, review), "bm25").answer(self.question)
                self.assertEqual(result["grounding_status"], "review_unavailable")
                self.assertEqual(result["angle"], "insufficient")
                self.assertFalse(result["sources"])

    def test_interpretation_requires_evidence_and_an_analogy(self):
        draft = {**self.good, "angle": "interpretation"}
        result = Chat(self.index, ScriptedModel(draft, self.review(), draft, self.review()), "bm25").answer(self.question)
        self.assertEqual(result["grounding_status"], "unsupported_after_review")

    def test_interpretation_requires_the_source_year_in_its_historical_statement(self):
        for year, expected in (("2011", "reviewed"), ("2012", "unsupported_after_review")):
            with self.subTest(year=year):
                draft = {**self.draft(
                    f"In {year} I described English as a common platform. "
                    "I would use a shared language if communication remained a barrier."
                ), "angle": "interpretation"}
                report = self.review()
                report["checks"].extend(self.review("inference", unit=2)["checks"])
                result = Chat(self.index, ScriptedModel(draft, report, draft, report), "bm25").answer(self.question)
                self.assertEqual(result["grounding_status"], expected)

    def test_quote_does_not_turn_advocacy_into_an_official_action(self):
        draft = self.draft("I mandated that English become the working language.")
        trace = {}
        model = ScriptedModel(draft, self.review(), self.good, self.review())
        self.assertEqual(Chat(self.index, model, "bm25").answer(self.question, trace=trace)["grounding_status"],
                         "revised_and_reviewed")
        self.assertIn("formally imposing", trace["reviews"][0]["checks"][0]["reason"])

    def test_precision_checks_preserve_the_metric_and_the_action_attached_to_a_date(self):
        records = self.index.documents
        self.assertIn("metric", precision_issue("China's per-capita wealth was lower.", [records["pacific"]["note"]]))
        self.assertIn("request", precision_issue("I asked to move schools in January 1930.",
                                                [records["memoir-school"]["note"]]))
        self.assertFalse(precision_issue("I moved schools in January 1930.", [records["memoir-school"]["note"]]))

    def test_published_citation_uses_the_reviewed_passage(self):
        draft = {"angle": "documented", "points": [
            {"text": "English offered a common language.", "source_ids": ["mandarin"]}
        ]}
        payload = {"question": self.question, "previous_questions": [],
                   "sources": [self.source, self.index.documents["mandarin"]]}
        result = Chat(self.index, ScriptedModel(self.review())).review_answer(payload, draft)
        self.assertEqual(result["points"][0]["source_ids"], ["working-language"])
        self.assertEqual([record["id"] for record in result["sources"]], ["working-language"])

    def test_provider_error_does_not_publish_the_draft(self):
        result = Chat(self.index, ScriptedModel(self.good, ChatUnavailable("Provider unavailable.")),
                      "bm25").answer(self.question)
        self.assertEqual(result["grounding_status"], "review_unavailable")
        self.assertEqual(result["angle"], "insufficient")


if __name__ == "__main__":
    unittest.main()
