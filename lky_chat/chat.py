import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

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
    def __init__(self, name=DEFAULT_MODEL):
        self.name = name
        if re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", name) is None:
            raise ValueError("Expected a Gemini API model ID")

    def generate(self, system, payload):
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
                "responseJsonSchema": ANSWER_SCHEMA,
            },
        }).encode()
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.name}:generateContent",
            data=content, headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        for attempt, timeout in enumerate((60, 105)):
            try:
                with urlopen(request, timeout=timeout) as result:
                    response = json.load(result)
                candidate = response["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ChatUnavailable("Gemini stopped before returning a complete answer.")
                parts = candidate["content"]["parts"]
                return json.loads("".join(part["text"] for part in parts if not part.get("thought")))
            except HTTPError as error:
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
            time.sleep(3)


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
    def __init__(self, index, model, method=DEFAULT_RETRIEVAL):
        self.index = index
        self.model = model
        self.method = method
        self.system = (ROOT / "prompts/chat-system.txt").read_text(encoding="utf-8")

    def answer(self, question, previous_questions=()):
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 600:
            raise ValueError("Enter a question of 1 to 600 characters.")
        if not isinstance(previous_questions, (list, tuple)) or len(previous_questions) > 2:
            raise ValueError("At most two earlier questions can be provided.")
        if any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 600 for item in previous_questions):
            raise ValueError("Each earlier question must be 1 to 600 characters.")
        question = question.strip()
        query = search_query(question, previous_questions)
        documents = self.index.search(query, method=self.method)
        if documents:
            payload = {"question": question, "previous_questions": list(previous_questions), "sources": documents}
            response = self.model.generate(self.system, payload)
            try:
                answer = validate_answer(response, documents)
            except ValueError as error:
                raise ChatUnavailable(f"The answer could not be shown. {error}.") from None
            if answer["angle"] == "insufficient":
                # Keep the model's decision; avoid publishing unsupported details in its explanation.
                answer["points"] = [{"text": INSUFFICIENT_TEXT, "source_ids": []}]
        else:
            answer = {
                "angle": "insufficient",
                "points": [{"text": INSUFFICIENT_TEXT, "source_ids": []}],
            }
        cited = {key for point in answer["points"] for key in point["source_ids"]}
        return {
            **answer,
            "retrieval": self.method,
            "retrieved_ids": [document["id"] for document in documents],
            "sources": [document for document in documents if document["id"] in cited],
        }
