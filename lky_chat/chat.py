import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .grounding import REVIEW_SCHEMA, answer_units, evidence_spans, validate_review
from .retrieval import ROOT, search_query

DEFAULT_MODEL = "gemini-3.1-flash-lite"
DEFAULT_RETRIEVAL = "hybrid"
ANGLES = {"documented", "interpretation", "insufficient"}
INSUFFICIENT_TEXT = "The available record gives me too little to answer that."
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "angle": {"type": "string", "enum": sorted(ANGLES)},
        "points": {
            "type": "array", "minItems": 1, "maxItems": 2,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "source_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "source_ids"],
            },
        },
    },
    "required": ["angle", "points"],
}


class ChatUnavailable(Exception):
    """The generation service could not supply a usable answer."""


class Gemini:
    def __init__(self, name=DEFAULT_MODEL, *, min_interval=0):
        self.name = name
        self.min_interval = min_interval
        self.last_request = 0
        if re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", name) is None:
            raise ValueError("Expected a Gemini API model ID")

    def generate(self, system, payload, *, schema=ANSWER_SCHEMA):
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise ChatUnavailable("Set GEMINI_API_KEY before using live chat.")
        content = json.dumps({
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
            "generationConfig": {
                "maxOutputTokens": 2500,
                "thinkingConfig": {"thinkingLevel": "low"},
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }).encode()
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.name}:generateContent",
            data=content, headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        for attempt, timeout in enumerate((60, 105)):
            delay = self.min_interval - (time.monotonic() - self.last_request)
            if delay > 0:
                time.sleep(delay)
            self.last_request = time.monotonic()
            retry_delay = 3
            try:
                with urlopen(request, timeout=timeout) as result:
                    response = json.load(result)
                candidate = response["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ChatUnavailable("Gemini stopped before returning a complete answer.")
                parts = candidate["content"]["parts"]
                return json.loads("".join(part["text"] for part in parts if not part.get("thought")))
            except HTTPError as error:
                if error.code == 429:
                    header = error.headers.get("Retry-After", "")
                    retry_delay = min(max(int(header), 5), 60) if header.isdecimal() else 15
                error.close()
                if error.code not in {429, 500, 502, 503, 504} or attempt:
                    raise ChatUnavailable(f"Gemini returned HTTP {error.code}.") from None
            except TimeoutError:
                if attempt:
                    raise ChatUnavailable("The Gemini request timed out.") from None
            except URLError as error:
                if attempt:
                    reason = type(error.reason).__name__
                    raise ChatUnavailable(f"The Gemini connection failed ({reason}).") from None
            except (KeyError, IndexError, TypeError, ValueError):
                raise ChatUnavailable("Gemini returned an unreadable answer.") from None
            time.sleep(retry_delay)


def validate_answer(answer, documents):
    if not isinstance(answer, dict) or not isinstance(answer.get("angle"), str):
        raise ValueError("Missing answer type")
    angle = answer["angle"]
    points = answer.get("points")
    if angle not in ANGLES or not isinstance(points, list) or not 1 <= len(points) <= 2:
        raise ValueError("Invalid answer format")
    if angle == "insufficient" and len(points) != 1:
        raise ValueError("Expected one statement of insufficient evidence")
    known_ids = {document["id"] for document in documents}
    clean_points = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("Invalid answer paragraph")
        text = point.get("text")
        ids = point.get("source_ids")
        if not isinstance(text, str) or not text.strip() or len(text) > 1200:
            raise ValueError("Invalid answer text")
        if re.search(r"https?://", text, re.IGNORECASE):
            raise ValueError("Source URLs must come from the corpus")
        if not isinstance(ids, list) or any(not isinstance(key, str) or key not in known_ids for key in ids):
            raise ValueError("Citation was not in the retrieved source pack")
        if bool(ids) == (angle == "insufficient"):
            raise ValueError("Incorrect citations for this answer type")
        clean_points.append({"text": text.strip(), "source_ids": list(dict.fromkeys(ids))})
    return {"angle": angle, "points": clean_points}


class Chat:
    def __init__(self, index, model, method=DEFAULT_RETRIEVAL, *, verify=True):
        self.index = index
        self.model = model
        self.method = method
        self.verify = verify
        self.system = (ROOT / "prompts/chat-system.txt").read_text(encoding="utf-8")
        self.review_system = (ROOT / "prompts/verify-system.txt").read_text(encoding="utf-8")

    def answer(self, question, previous_questions=(), *, trace=None):
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 600:
            raise ValueError("Enter a question of 1 to 600 characters.")
        if not isinstance(previous_questions, (list, tuple)) or len(previous_questions) > 2:
            raise ValueError("At most two earlier questions can be provided.")
        if any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 600 for item in previous_questions):
            raise ValueError("Each earlier question must be 1 to 600 characters.")
        question = question.strip()
        query = search_query(question, previous_questions)
        documents = self.index.search(query, method=self.method)
        if not documents:
            return self._result(self._insufficient(), documents, "no_sources")
        payload = {"question": question, "previous_questions": list(previous_questions), "sources": documents}
        response = self.model.generate(self.system, payload)
        try:
            draft = validate_answer(response, documents)
        except ValueError as error:
            raise ChatUnavailable(f"The answer could not be shown. {error}.") from None
        if draft["angle"] == "insufficient":
            return self._result(self._insufficient(), documents, "insufficient")
        if not self.verify:
            return self._result(draft, documents, "unreviewed")
        return self.review_answer(payload, draft, trace=trace)

    def review_answer(self, payload, draft, *, trace=None):
        documents = payload["sources"]
        draft = validate_answer(draft, documents)
        if trace is None:
            trace = {}
        trace.update({"draft": draft, "reviews": []})
        if draft["angle"] == "insufficient":
            return self._result(self._insufficient(), documents, "insufficient")

        candidate = draft
        for allow_rewrite in (True, False):
            units = answer_units(candidate)
            review_sources = [{**document, "evidence_spans": evidence_spans(document)} for document in documents]
            review_input = {**payload, "sources": review_sources, "draft": candidate, "units": units}
            try:
                raw_report = self.model.generate(self.review_system, review_input, schema=REVIEW_SCHEMA)
                report = validate_review(raw_report, units, candidate, documents)
            except (ChatUnavailable, ValueError) as error:
                trace["reviews"].append({"units": units, "error": str(error)})
                return self._result(self._insufficient(), documents, "review_unavailable")
            trace["reviews"].append({"units": units, **report})
            if report["passed"]:
                status = "reviewed" if allow_rewrite else "revised_and_reviewed"
                point_sources = [dict() for _ in candidate["points"]]
                for check in report["checks"]:
                    point = units[check["unit"] - 1]["point"]
                    point_sources[point].update(dict.fromkeys(anchor["source_id"] for anchor in check["evidence"]))
                candidate = {**candidate, "points": [
                    {**point, "source_ids": list(sources)}
                    for point, sources in zip(candidate["points"], point_sources, strict=True)
                ]}
                result = self._result(candidate, documents, status)
                result["evidence"] = list({
                    (anchor["source_id"], anchor["span"]): anchor
                    for check in report["checks"] for anchor in check["evidence"]
                }.values())
                return result
            if not allow_rewrite:
                break
            context = {"draft": candidate, "issues": [
                check["reason"] for check in report["checks"]
                if check["verdict"] in ("overstates", "insufficient")
            ], "structure_error": report["structure_error"]}
            try:
                rewrite = self.model.generate(self.system, {**payload, "revision_context": context})
                candidate = validate_answer(rewrite, documents)
            except (ChatUnavailable, ValueError) as error:
                trace["rewrite_error"] = str(error)
                return self._result(self._insufficient(), documents, "review_unavailable")
            trace["rewrite"] = candidate
            if candidate["angle"] == "insufficient":
                break
        return self._result(self._insufficient(), documents, "unsupported_after_review")

    @staticmethod
    def _insufficient():
        return {"angle": "insufficient", "points": [{"text": INSUFFICIENT_TEXT, "source_ids": []}]}

    def _result(self, answer, documents, grounding_status):
        cited = {key for point in answer["points"] for key in point["source_ids"]}
        return {
            **answer,
            "grounding_status": grounding_status,
            "retrieval": self.method,
            "retrieved_ids": [document["id"] for document in documents],
            "sources": [document for document in documents if document["id"] in cited],
        }
