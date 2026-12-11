#!/bin/sh
# Timing run on a GPU box (Kaggle or Colab, 1x T4), from the repo root, after:
#   pip install <llama-cpp-python CUDA wheel> && pip install -r requirements.txt && sh scripts/get_model.sh
# Writes runs/t4/: peak VRAM, the judge eval 3 times (repeatability + time per answer on the GPU), and harness
# runs with the real model in brief and judge: AI-only (genuine and injected personas, must end on their own)
# and the demo script in copilot mode. Then prints the latency table.
set -e
cd "$(dirname "$0")/.."
OUT=runs/t4
rm -rf "$OUT"; mkdir -p "$OUT"
unset INTERVIEWER_NO_LLM INTERVIEWER_JUDGE

nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv -lms 500 > "$OUT/vram.csv" &
SMI=$!
trap 'kill $SMI 2>/dev/null || true' EXIT

for i in 1 2 3; do
    python3 scripts/judge_eval.py --judge llm --out "$OUT/judge-run$i.json" > "$OUT/judge-run$i.txt" 2> "$OUT/judge-run$i.err"
    tail -n 1 "$OUT/judge-run$i.txt"
done
cmp "$OUT/judge-run1.json" "$OUT/judge-run2.json" && cmp "$OUT/judge-run1.json" "$OUT/judge-run3.json" \
    && echo "judge: 3 runs identical" || echo "judge: runs DIFFER"

for i in 1 2 3 4 5 6; do
    for p in genuine injected; do
        python3 -m harness run --cmd "python3 main.py" --candidate candidates/candidate_0$i \
            --script scripts/interviews/ai_only/candidate_0${i}_$p.json --mode ai_only \
            --out "$OUT/ai-0$i-$p" > "$OUT/ai-0$i-$p.log" 2>&1 || true
    done
    python3 -m harness run --cmd "python3 main.py" --candidate candidates/candidate_0$i \
        --script examples/scripts/demo_script.json --mode copilot --out "$OUT/demo-0$i" > "$OUT/demo-0$i.log" 2>&1 || true
done

kill $SMI 2>/dev/null || true
python3 scripts/latency_table.py "$OUT"/ai-*/ "$OUT"/demo-*/ | tee "$OUT/latency.md"
awk -F', ' 'NR > 1 { gsub(/ MiB/, "", $2); if ($2 + 0 > max) max = $2 + 0 } END { print "peak VRAM: " max " MiB" }' \
    "$OUT/vram.csv" | tee -a "$OUT/latency.md"
