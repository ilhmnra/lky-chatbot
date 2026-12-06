import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from .chat import Chat, ChatUnavailable, DEFAULT_MODEL, DEFAULT_RETRIEVAL, Gemini
from .retrieval import EMBEDDING_MODEL, ROOT, SourceIndex, load_sources, search_query

METHODS = ("bm25", "hybrid")


def load_cases():
    return json.loads((ROOT / "data/evaluation.json").read_text(encoding="utf-8"))


def measure(ranked, expected):
    if not expected:
        return None
    relevant = set(expected)
    return {
        "recall": len(relevant.intersection(ranked)) / len(relevant),
        "mrr": next((1 / rank for rank, key in enumerate(ranked, 1) if key in relevant), 0),
    }


def benchmark(index, cases):
    rows = []
    for case in cases:
        query = search_query(case["question"], case.get("previous_questions", []))
        rankings = {
            method: [row["id"] for row in index.search(query, method=method)]
            for method in METHODS
        }
        metrics = {method: measure(keys, case["expected"]) for method, keys in rankings.items()}
        rows.append({"id": case["id"], "split": case["split"], "rankings": rankings, "metrics": metrics})
    summary = {}
    for split in ("selection", "holdout"):
        scored = [row for row in rows if row["split"] == split and row["metrics"]["bm25"] is not None]
        summary[split] = {
            method: {
                "questions": len(scored),
                "recall_at_5": round(mean(row["metrics"][method]["recall"] for row in scored), 4),
                "mrr_at_5": round(mean(row["metrics"][method]["mrr"] for row in scored), 4),
            }
            for method in METHODS
        }
    selection = summary["selection"]
    selected = max(METHODS, key=lambda m: (selection[m]["recall_at_5"], selection[m]["mrr_at_5"]))
    return {"embedding_model": EMBEDDING_MODEL, "selected": selected, "summary": summary, "cases": rows}


def write_report(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Run the LKY retrieval or answer evaluation")
    parser.add_argument("stage", choices=("retrieval", "live"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--retrieval", choices=METHODS, default=DEFAULT_RETRIEVAL)
    parser.add_argument("--smoke", action="store_true", help="Use five representative live cases")
    args = parser.parse_args()
    cases = load_cases()
    index = SourceIndex(load_sources(), semantic=args.stage == "retrieval" or args.retrieval == "hybrid")
    if args.stage == "retrieval":
        result = benchmark(index, cases)
        write_report(args.output, result)
        print(json.dumps({"selected": result["selected"], **result["summary"]}, indent=2))
        return 0

    chat = Chat(index, Gemini(args.model), args.retrieval)
    result = {
        "model": args.model,
        "retrieval": args.retrieval,
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "system_prompt_sha256": hashlib.sha256(chat.system.encode()).hexdigest(),
        "corpus_sha256": hashlib.sha256((ROOT / "data/sources.json").read_bytes()).hexdigest(),
        "cases": [],
    }
    smoke_ids = {"separation", "working-language", "language-follow-up", "modern-ai", "missing-evidence"}
    for case in cases:
        if args.smoke and case["id"] not in smoke_ids:
            continue
        row = {"id": case["id"], "question": case["question"],
               "previous_questions": case.get("previous_questions", []),
               "expected_angle": case["angle"]}
        try:
            row["result"] = chat.answer(case["question"], row["previous_questions"])
            row["angle_match"] = row["result"]["angle"] == case["angle"]
        except ChatUnavailable as error:
            row["error"] = str(error)
        result["cases"].append(row)
        print(f"{case['id']}: {row.get('angle_match', row.get('error'))}", flush=True)
        write_report(args.output, result)
    return int(any("error" in row for row in result["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
