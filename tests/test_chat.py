import unittest

from lky_chat.chat import Chat, ChatUnavailable, INSUFFICIENT_TEXT, validate_answer
from lky_chat.evaluate import load_cases, measure
from lky_chat.retrieval import SourceIndex, load_sources, search_query


class StubModel:
    def __init__(self, response):
        self.response = response
        self.payload = None

    def generate(self, system, payload):
        self.payload = payload
        return self.response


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
        self.assertEqual(len({case["id"] for case in cases}), len(cases))
        self.assertTrue(all(set(case["expected"]) <= self.index.documents.keys() for case in cases))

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
        result = Chat(self.index, model, "bm25").answer(question)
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


if __name__ == "__main__":
    unittest.main()
