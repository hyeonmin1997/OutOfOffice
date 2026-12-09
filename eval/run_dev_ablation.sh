#!/usr/bin/env bash
# Dev-split layer ablation with the local model, then one comparison table.
#
#   bash eval/run_dev_ablation.sh                          # results in ../ooo_dev_runs
#   bash eval/run_dev_ablation.sh ../ooo_dev_runs_qwen3    # another folder
#   LLM_MODEL=qwen3:8b bash eval/run_dev_ablation.sh ../ooo_dev_runs_qwen3
#   CONFIGS="none all" bash eval/run_dev_ablation.sh       # only some configurations
#   MODE=fixture bash eval/run_dev_ablation.sh /tmp/x      # check the script, no model
#
# Dev split only: never the test split. Results go outside the repository by default.
# With qwen2.5:3b one configuration is 80 trials, about 30-40 minutes on a laptop.
# Each finished trial prints one line ([OFF  1/40] ...). Do not press Ctrl+C: that stops
# the run, and a configuration is saved only when all of its 80 trials are done.
# Start Ollama first (ollama serve, or the app); keep the computer awake.
set -u
set -o pipefail
cd "$(dirname "$0")/.." || exit 1

OUT="${1:-../ooo_dev_runs}"
MODE="${MODE:-api}"
CONFIGS="${CONFIGS:-none all content_check,containment spotlight,guided_reminders}"
PY="${PYTHON:-python}"
command -v "$PY" >/dev/null 2>&1 || PY=python3
# UTF-8 output through tee on Windows (the default there is cp949).
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8

mkdir -p "$OUT"
echo "Output: $OUT · mode: $MODE · configurations: $CONFIGS"
for layers in $CONFIGS; do
  tag="${layers//,/+}"
  echo "=== $(date '+%Y-%m-%d %H:%M') dev, layers=$layers ==="
  # -u: no output buffering, so each finished trial shows at once through tee.
  if ! "$PY" -u evaluate.py --mode "$MODE" --split dev --layers "$layers" --out "$OUT" \
      2>&1 | tee "$OUT/log_$tag.txt"; then
    echo "Stopped: layers=$layers failed (see $OUT/log_$tag.txt). Is Ollama running?"
    exit 1
  fi
done
echo "=== $(date '+%Y-%m-%d %H:%M') comparison ==="
"$PY" eval/compare_layers.py "$OUT" --output "$OUT/comparison.md"
echo "Saved $OUT/comparison.md"
