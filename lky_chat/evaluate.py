import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from .chat import Chat, ChatUnavailable, DEFAULT_MODEL, DEFAULT_RETRIEVAL, Gemini
from .retrieval import EMBEDDING_MODEL, ROOT, SourceIndex, load_sources, search_query

METHODS = ("bm25", "hybrid")


def load_cases(suite="regression"):
    name = "fresh-evaluation.json" if suite == "fresh" else "evaluation.json"
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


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


def digest(path):
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def evaluate_live(args):
    baseline_path = ROOT / "results/live-evaluation.json"
    all_suites = ("regression", "fresh") if args.suite == "all" else (args.suite,)
    model = Gemini(args.model, min_interval=5)
    result = {
        "model": args.model,
        "retrieval": args.retrieval,
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator_prompt_sha256": digest(ROOT / "prompts/chat-system.txt"),
        "verifier_prompt_sha256": digest(ROOT / "prompts/verify-system.txt"),
        "baseline_corpus_sha256": digest(ROOT / "data/sources.json"),
        "additional_corpus_sha256": digest(ROOT / "data/additional-sources.json"),
        "baseline_report_sha256": digest(baseline_path),
        "cases": [],
    }
    for suite in all_suites:
        documents = load_sources(include_additional=suite == "fresh")
        by_id = {record["id"]: record for record in documents}
        # The paired run uses exactly the original draft and retrieved source pack.
        index = None
        if suite == "regression":
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
            if baseline["model"] != args.model or baseline["retrieval"] != args.retrieval:
                raise ValueError("Regression uses the same model and retriever as the recorded baseline.")
            if baseline["corpus_sha256"] != result["baseline_corpus_sha256"]:
                raise ValueError("Regression corpus has changed since the baseline.")
            baseline_cases = {row["id"]: row for row in baseline["cases"]}
        else:
            index = SourceIndex(documents, semantic=args.retrieval == "hybrid")
        chat = Chat(index, model, args.retrieval)
        for case in load_cases(suite):
            if args.case and case["id"] not in args.case:
                continue
            row = {"id": case["id"], "suite": suite, "question": case["question"],
                   "previous_questions": case.get("previous_questions", []),
                   "expected_angle": case["angle"], "trace": {}}
            started = time.monotonic()
            try:
                if suite == "regression":
                    original = baseline_cases[case["id"]]
                    if original["question"] != row["question"] or original["previous_questions"] != row["previous_questions"]:
                        raise ValueError(f"The recorded question changed for {case['id']}.")
                    draft = original["result"]
                    payload = {"question": row["question"], "previous_questions": row["previous_questions"],
                               "sources": [by_id[key] for key in draft["retrieved_ids"]]}
                    row["result"] = chat.review_answer(payload, draft, trace=row["trace"])
                else:
                    row["result"] = chat.answer(row["question"], row["previous_questions"], trace=row["trace"])
                row["angle_match"] = row["result"]["angle"] == case["angle"]
            except (ChatUnavailable, ValueError) as error:
                row["error"] = str(error)
            row["seconds"] = round(time.monotonic() - started, 2)
            result["cases"].append(row)
            print(f"{suite}/{case['id']}: {row.get('result', {}).get('grounding_status', row.get('error'))}",
                  flush=True)
            write_report(args.output, result)
    return int(any("error" in row or row["result"]["grounding_status"] == "review_unavailable"
                   for row in result["cases"]))


def main():
    parser = argparse.ArgumentParser(description="Run the LKY retrieval or answer evaluation")
    parser.add_argument("stage", choices=("retrieval", "live"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--retrieval", choices=METHODS, default=DEFAULT_RETRIEVAL)
    parser.add_argument("--suite", choices=("all", "regression", "fresh"), default="all")
    parser.add_argument("--case", action="append", help="Run only these case IDs")
    args = parser.parse_args()
    if args.stage == "retrieval":
        index = SourceIndex(load_sources(include_additional=False), semantic=True)
        result = benchmark(index, load_cases())
        write_report(args.output, result)
        print(json.dumps({"selected": result["selected"], **result["summary"]}, indent=2))
        return 0
    if args.case:
        suites = ("regression", "fresh") if args.suite == "all" else (args.suite,)
        known = {case["id"] for suite in suites for case in load_cases(suite)}
        if set(args.case) - known:
            parser.error("Every requested case must be in the selected suite.")
    return evaluate_live(args)


if __name__ == "__main__":
    raise SystemExit(main())
