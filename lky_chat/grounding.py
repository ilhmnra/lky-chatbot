import re


# Paragraphs stay intact for readers. Ordinal sentence units give the review a
# coverage check so an answer cannot pass by verifying only its strongest claim.
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
ABBREVIATION = re.compile(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|St|etc)\.$")
ANCHOR_SCHEMA = {
    "type": "object",
    "properties": {"source_id": {"type": "string"}, "span_id": {"type": "string"}},
    "required": ["source_id", "span_id"],
}
CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "unit": {"type": "integer"},
        "verdict": {"type": "string", "enum": ["supported", "inference", "overstates", "insufficient"]},
        "evidence": {"type": "array", "items": ANCHOR_SCHEMA},
        "reason": {"type": "string"},
    },
    "required": ["unit", "verdict", "evidence", "reason"],
}


REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"checks": {"type": "array", "items": CHECK_SCHEMA}},
    "required": ["checks"],
}

OFFICIAL_ACTION = re.compile(r"\b(?:mandated|enacted|outlawed|legislated|decreed)\b", re.I)
OFFICIAL_EVIDENCE = re.compile(r"\b(?:mandat\w*|enact\w*|outlaw\w*|legislat\w*|decree\w*|compulsory)\b", re.I)
WEALTH_METRIC = re.compile(r"\bper[- ](?:capita|person)\s+wealth\b", re.I)
CERTAINTY = re.compile(r"\b(?:ensured|guaranteed|only (?:reliable|way|reason|cause))\b", re.I)
CONDITIONAL = re.compile(r"\b(?:if|unless|provided that|as long as)\b", re.I)
REQUEST_DATE = re.compile(
    r"\b(?:asked|requested|applied|petitioned)\b[^.!?;]{0,90}\bin\s+"
    r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4})\b",
    re.I,
)


def sentences(text):
    start = 0
    for match in SENTENCE_BOUNDARY.finditer(text):
        if not ABBREVIATION.search(text[:match.start()]):
            yield text[start:match.start()]
            start = match.end()
    if start < len(text):
        yield text[start:]


def answer_units(answer):
    units = []
    for index, point in enumerate(answer["points"]):
        for sentence in sentences(point["text"]):
            units.append({"id": len(units) + 1, "point": index, "text": sentence})
    return units


def evidence_spans(document):
    spans = [{"id": "quote", "field": "quote", "text": document["quote"]}] if document["quote"] else []
    spans.extend({"id": f"note-{index}", "field": "note", "text": sentence}
                 for index, sentence in enumerate(sentences(document["note"]), 1))
    return spans


def precision_issue(sentence, evidence):
    # These narrow checks catch empirically observed scope errors. The semantic
    # reviewer still has to establish that each claim follows from its passage.
    combined = " ".join(evidence)
    if OFFICIAL_ACTION.search(sentence) and not OFFICIAL_EVIDENCE.search(combined):
        return "Distinguish proposing or advocating a policy from formally imposing it."
    if WEALTH_METRIC.search(sentence) and not WEALTH_METRIC.search(combined):
        return "Use the source's metric. Per-capita output or income is not per-capita wealth."
    if CERTAINTY.search(sentence) and not CERTAINTY.search(combined):
        return "Report the stated contribution or possibility without making it a guarantee or exclusive cause."
    request = REQUEST_DATE.search(sentence)
    if request and not any(
        match and match.group(1).casefold() == request.group(1).casefold()
        for match in map(REQUEST_DATE.search, evidence)
    ):
        return "The occurrence date does not establish when the request was made."
    return ""


def validate_review(report, units, answer, documents):
    if not isinstance(report, dict):
        raise ValueError("The verifier response was not an object.")
    checks = report.get("checks")
    if not isinstance(checks, list):
        raise ValueError("The verifier response was incomplete.")
    unit_by_id = {unit["id"]: unit for unit in units}
    sources = {doc["id"]: doc for doc in documents}
    seen = set()
    verified = []
    for check in checks:
        if not isinstance(check, dict) or type(check.get("unit")) is not int:
            raise ValueError("The verifier returned an invalid sentence ID.")
        unit_id, verdict = check["unit"], check.get("verdict")
        evidence, reason = check.get("evidence"), check.get("reason")
        if unit_id not in unit_by_id or unit_id in seen:
            raise ValueError("The verifier did not check each sentence exactly once.")
        seen.add(unit_id)
        if verdict not in ("supported", "inference", "overstates", "insufficient"):
            raise ValueError("The verifier returned an unrecognized verdict.")
        if not isinstance(reason, str) or not reason.strip() or not isinstance(evidence, list):
            raise ValueError("The verifier returned an incomplete check.")

        anchors = []
        for anchor in evidence:
            if not isinstance(anchor, dict):
                raise ValueError("The verifier returned an invalid evidence span.")
            source_id, span_id = anchor.get("source_id"), anchor.get("span_id")
            if not isinstance(source_id, str) or source_id not in sources:
                raise ValueError("The verifier cited a source outside the retrieved records.")
            document = sources[source_id]
            entry = next((entry for entry in evidence_spans(document) if entry["id"] == span_id), None)
            if entry is None or entry["text"] not in document[entry["field"]]:
                raise ValueError("A verifier span did not match its source exactly.")
            anchors.append({"source_id": source_id, "field": entry["field"],
                            "span": entry["text"], "span_id": entry["id"]})

        accepted = verdict in ("supported", "inference")
        if accepted and not anchors:
            raise ValueError("A supported statement had no evidence span.")
        if verdict == "inference" and answer["angle"] != "interpretation":
            raise ValueError("An inference appeared in a historical reconstruction.")
        if verdict == "supported":
            issue = precision_issue(unit_by_id[unit_id]["text"], [anchor["span"] for anchor in anchors])
            if issue:
                verdict, reason = "overstates", issue
        verified.append({"unit": unit_id, "verdict": verdict, "evidence": anchors, "reason": reason})

    if seen != unit_by_id.keys():
        raise ValueError("The verifier left one or more sentences unchecked.")
    passed = all(check["verdict"] in ("supported", "inference") for check in verified)
    structure_error = ""
    if passed and answer["angle"] == "interpretation":
        dated = [
            check["unit"] for check in verified if (
            check["verdict"] == "supported"
            and any(re.search(r"\b" + re.escape(sources[anchor["source_id"]]["date"][:4]) + r"\b",
                              unit_by_id[check["unit"]]["text"])
                    for anchor in check["evidence"])
            )
        ]
        inference = [check["unit"] for check in verified if check["verdict"] == "inference"]
        passed = bool(dated and inference and min(dated) < min(inference)
                      and any(CONDITIONAL.search(unit_by_id[key]["text"]) for key in inference))
        if not passed:
            structure_error = "Use a dated historical observation followed by a separate conditional recommendation."
    return {"checks": verified, "passed": passed, "structure_error": structure_error}
