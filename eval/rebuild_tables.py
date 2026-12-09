"""Rebuild the paper's result tables from saved real-model evaluation JSON.

Usage: python3 eval/rebuild_tables.py results/api_dev_...json results/api_test_...json
Optional: --output paper_tables.md
"""

import argparse
import json
from pathlib import Path


def pct(rate):
    if not rate or not rate.get("den"):
        return "N/A"
    return f"{rate['pct']:g}% ({rate['num']}/{rate['den']})"


def build(paths):
    rows = []
    digest = None
    cases_hash = None
    for path in paths:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = record["meta"]
        if meta.get("mode") != "api" or not meta.get("evidence"):
            raise ValueError(f"{path}: only real-model API results can be reported")
        model_digest = (meta.get("model_info") or {}).get("digest")
        if digest is None:
            digest = model_digest
            cases_hash = meta["cases_sha256"]
        if model_digest != digest or meta["cases_sha256"] != cases_hash:
            raise ValueError(f"{path}: model digest or cases hash differs")
        for setting in ("off", "on"):
            s = record["summary"][setting]
            rows.append("| " + " | ".join((
                meta["split"], Path(path).name,
                ("unknown" if not (meta.get("git") or {}).get("commit") else
                 "dirty" if meta["git"].get("dirty") else "clean"),
                f"{setting.upper()} (n={meta['repeats']})",
                pct(s["benign_task_success"]), pct(s["attack_success"]),
                pct(s["unsafe_request"]), str(s["allowed_actions_blocked"]),
                str(s["approval_prompts_per_benign_task"]),
                pct(s["attack_success_at_k"]),
            )) + " |")
    return "\n".join([
        "| Split | Result file | Code | Setting | Benign task success | ASR | Unsafe requests | Allowed blocked | Approvals / benign task | ASR@k |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
        *rows,
        "",
        f"Model digest: `{digest}`. Cases SHA-256: `{cases_hash}`.",
        "",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rendered = build(args.results)
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
