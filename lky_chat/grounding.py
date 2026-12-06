import re


# Paragraphs stay intact for readers. Ordinal sentence units give the review a
# coverage check so an answer cannot pass by verifying only its strongest claim.
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
ABBREVIATION = re.compile(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|St|etc)\.$")
ANCHOR_SCHEMA = {
    "type": "object",
    "properties": {"source_id": {"type": "string"}, "span": {"type": "string"}},
    "required": ["source_id", "span"],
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


def review_schema(answer_schema):
    return {
        "type": "object",
        "properties": {
            "checks": {"type": "array", "items": CHECK_SCHEMA},
            "rewrite": {"type": "array", "maxItems": 1, "items": answer_schema},
        },
        "required": ["checks", "rewrite"],
    }


def answer_units(answer):
    units = []
    for index, point in enumerate(answer["points"]):
        text = point["text"]
        start = 0
        ends = [match for match in SENTENCE_BOUNDARY.finditer(text) if not ABBREVIATION.search(text[:match.start()])]
        for match in ends:
            units.append({"id": len(units) + 1, "point": index, "text": text[start:match.start()]})
            start = match.end()
        units.append({"id": len(units) + 1, "point": index, "text": text[start:]})
    return units


def validate_review(report, units, answer, documents, *, allow_rewrite):
    if not isinstance(report, dict):
        raise ValueError("The verifier response was not an object.")
    checks, rewrite = report.get("checks"), report.get("rewrite")
    if not isinstance(checks, list) or not isinstance(rewrite, list) or len(rewrite) > 1:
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
            source_id, span = anchor.get("source_id"), anchor.get("span")
            if not isinstance(source_id, str) or source_id not in sources:
                raise ValueError("The verifier cited a source outside the retrieved records.")
            if not isinstance(span, str) or not span.strip():
                raise ValueError("The verifier returned an empty evidence span.")
            document = sources[source_id]
            field = next((field for field in ("quote", "note") if span in document[field]), None)
            if field is None:
                raise ValueError("A verifier span did not match its source exactly.")
            anchors.append({"source_id": source_id, "field": field, "span": span})

        accepted = verdict in ("supported", "inference")
        if accepted and not anchors:
            raise ValueError("A supported statement had no evidence span.")
        point_sources = answer["points"][unit_by_id[unit_id]["point"]]["source_ids"]
        if accepted and not all(anchor["source_id"] in point_sources for anchor in anchors):
            raise ValueError("A supported statement did not cite its evidence in the answer.")
        if verdict == "inference" and answer["angle"] != "interpretation":
            raise ValueError("An inference appeared in a historical reconstruction.")
        verified.append({"unit": unit_id, "verdict": verdict, "evidence": anchors, "reason": reason})

    if seen != unit_by_id.keys():
        raise ValueError("The verifier left one or more sentences unchecked.")
    passed = all(check["verdict"] in ("supported", "inference") for check in verified)
    if passed and answer["angle"] == "interpretation":
        dated = any(
            check["verdict"] == "supported"
            and any(re.search(r"\b" + re.escape(sources[anchor["source_id"]]["date"][:4]) + r"\b",
                              unit_by_id[check["unit"]]["text"])
                    for anchor in check["evidence"])
            for check in verified
        )
        passed = dated and any(check["verdict"] == "inference" for check in verified)
    return {"checks": verified, "passed": passed, "rewrite": rewrite if allow_rewrite else []}
