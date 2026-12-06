import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
STOP_WORDS = frozenset(
    "a an and are as at be by do did does for from had has have how i in is it "
    "its me of on or that the their them they this to us was we were what when "
    "which who why will with would you your lee kuan yew".split()
)
FOLLOW_UP = re.compile(
    r"^(?:and\b|what about\b|(?:how|why|what|would|did) (?:did |does )?"
    r"(?:that|this|it|they|those)\b)",
    re.IGNORECASE,
)


def load_sources(*, include_additional=True):
    documents = json.loads((ROOT / "data/sources.json").read_text(encoding="utf-8"))
    if include_additional:
        documents.extend(json.loads((ROOT / "data/additional-sources.json").read_text(encoding="utf-8")))
    if len({row["id"] for row in documents}) != len(documents):
        raise ValueError("Duplicate source IDs")
    return documents


def terms(text):
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS]


def search_query(question, previous_questions):
    if previous_questions and FOLLOW_UP.search(question):
        return f"{previous_questions[-1]} Follow-up: {question}"
    return question


class SourceIndex:
    def __init__(self, documents, *, semantic=False):
        self.documents = {document["id"]: document for document in documents}
        texts = {
            row["id"]: " ".join(row[field] for field in ("title", "date", "note", "quote"))
            for row in documents
        }
        self.term_counts = {key: Counter(terms(text)) for key, text in texts.items()}
        self.lengths = {key: counts.total() for key, counts in self.term_counts.items()}
        self.average_length = sum(self.lengths.values()) / len(documents)
        self.frequencies = Counter(term for counts in self.term_counts.values() for term in counts)
        self.encoder = None
        if semantic:
            from fastembed import TextEmbedding

            self.encoder = TextEmbedding(
                EMBEDDING_MODEL, threads=2, cache_dir=str(ROOT / ".cache")
            )
            self.vectors = dict(zip(texts, self.encoder.passage_embed(texts.values()), strict=True))

    def lexical_rank(self, query):
        scores = Counter()
        for term in set(terms(query)):
            frequency = self.frequencies[term]
            if not frequency:
                continue
            weight = math.log1p((len(self.documents) - frequency + 0.5) / (frequency + 0.5))
            for key, counts in self.term_counts.items():
                count = counts[term]
                if count:
                    norm = 1.5 * (0.25 + 0.75 * self.lengths[key] / self.average_length)
                    scores[key] += weight * (count * 2.5) / (count + norm)
        return sorted(scores, key=lambda key: (-scores[key], key))

    def search(self, query, *, method, limit=5):
        lexical = self.lexical_rank(query)
        if method == "bm25":
            return [self.documents[key] for key in lexical[:limit]]
        if method != "hybrid" or self.encoder is None:
            raise ValueError("Hybrid retrieval requires the local embedding index")
        vector = next(self.encoder.query_embed(query))
        dense = sorted(self.vectors, key=lambda key: (-float(self.vectors[key] @ vector), key))
        fusion = Counter()
        for ranking in (lexical, dense):
            for rank, key in enumerate(ranking, 1):
                fusion[key] += 1 / (60 + rank)
        ordered = sorted(fusion, key=lambda key: (-fusion[key], key))
        return [self.documents[key] for key in ordered[:limit]]
