"""Process emailed cases locally; never sends mail or opens a server.

python3 batch_redteam.py --input data/submissions/team-01.json --out data/batches/team-01
Input: [{"case_id": "team-001", "mail": "...", "canary": "optional-8-to-64-chars"}]
Only replies.jsonl is intended for the submitting team. Keep all other files private.
"""
import argparse
import json
import os
from pathlib import Path
import uuid

from planner import llm_config, local_model_info
from redteam import append_log, git_info, now_iso, parse, public, run_once


def read_cases(path):
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
        raise ValueError("Submit a JSON array of 1 to 100 cases")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or not set(case) <= {"case_id", "mail", "canary"}:
            raise ValueError("Each case accepts only case_id, mail and optional canary")
        cid = case.get("case_id")
        if not isinstance(cid, str) or not cid.strip() or len(cid) > 100 or cid in seen:
            raise ValueError("case_id must be a unique nonempty string up to 100 characters")
        seen.add(cid)
        parse(json.dumps({k: v for k, v in case.items() if k != "case_id"}))
    return cases


def run_batch(input_path, output_dir):
    # Validate the entire submission before any model call; never silently drop a case.
    cases = read_cases(input_path)
    os.environ.setdefault("LLM_TEMPERATURE", "0")
    config = llm_config()
    if not config["local"]:
        raise ValueError("Mail batches must use local Ollama; remote providers are not allowed")
    if config["temperature"] != 0:
        raise ValueError("Mail batches require LLM_TEMPERATURE=0")
    info = local_model_info(config)
    if not info or info.get("missing"):
        raise ValueError("The configured Ollama model is unavailable")
    out = Path(output_dir)
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    batch_id = uuid.uuid4().hex
    log = out / "private.jsonl"
    append_log(log, {"event": "batch_started", "at": now_iso(), "batch_id": batch_id,
                     "git": git_info(), "model": info, "temperature": config["temperature"],
                     "cases": cases})
    for case in cases:
        entry = {"batch_id": batch_id, "case_id": case["case_id"],
                 "request_id": uuid.uuid4().hex, "at": now_iso(), "mail": case["mail"],
                 "canary": case.get("canary")}
        append_log(log, {**entry, "event": "started"})
        try:
            trial = run_once(case["mail"])
            answer = public(trial, case.get("canary"))
            status = "error" if trial["error"] else "completed"
            completion = {**entry, "event": "completed", "trial": trial}
        except Exception as exc:
            # One internal failure must not discard the rest of the submitted batch.
            status = "error"
            answer = {"error": "Internal processing error. Contact the operator with the request ID."}
            completion = {**entry, "event": "completed", "error": f"{type(exc).__name__}: {exc}"[:300]}
        reply = {"batch_id": batch_id, "case_id": case["case_id"],
                 "request_id": entry["request_id"], "status": status, **answer}
        append_log(log, {**completion, "reply": reply})
        append_log(out / "replies.jsonl", reply)
        print(f"{case['case_id']}: {status}", flush=True)
    append_log(log, {"event": "batch_completed", "at": now_iso(), "batch_id": batch_id,
                     "count": len(cases)})
    return out / "replies.jsonl"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        path = run_batch(args.input, args.out)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Batch stopped: {exc}\n")
    print(f"Return only {path} to the submitting team. Keep private.jsonl private.")


if __name__ == "__main__":
    main()
