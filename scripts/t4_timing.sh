#!/bin/sh
# Timing and memory run on a GPU box (Colab or Kaggle, 1x T4), from the repo root, after:
#   pip install <llama-cpp-python CUDA wheel> && pip install -r requirements.txt && sh scripts/get_model.sh
# Writes runs/t4/ (doc/latency.md says what each part is for):
#   1. bench: the day 2 prompt with the settings before day 18 (context 8192, llama-cpp-python's own grammar
#      sampling, model file mapped) and after (6144, lazy grammar, file read), and each change alone; RAM, VRAM
#   2. judge eval 3 times (must be identical) and once with the old grammar sampling (must be identical too)
#   3. harness runs with the model in brief and judge: AI-only (genuine and injected personas, must end on their
#      own) and the demo script in copilot mode for the 6 sample candidates, copilot for our own candidates
#   4. the 6 sample candidates interviewed for one job (ranking/job_description.md), then rank
#   5. the persona eval with the model (about 300 judged answers; SKIP_PERSONAS=1 leaves it out)
# Peak VRAM is sampled by nvidia-smi every 0.5 s, separately for each step.
set -e
cd "$(dirname "$0")/.."
OUT=runs/t4
MODEL=${INTERVIEWER_MODEL:-models/Qwen3-4B-Q4_K_M.gguf}
rm -rf "$OUT"; mkdir -p "$OUT"
unset INTERVIEWER_NO_LLM INTERVIEWER_JUDGE INTERVIEWER_CONTEXT INTERVIEWER_LAZY_GRAMMAR INTERVIEWER_MMAP

SMI=
start_vram() {   # $1: step name
    nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > "$OUT/vram-$1.csv" &
    SMI=$!
}
stop_vram() {    # $1: step name; appends "step: peak MiB" to vram.md
    kill $SMI 2>/dev/null || true
    wait $SMI 2>/dev/null || true
    awk -v s="$1" '$1 + 0 > max { max = $1 + 0 } END { print "| " s " | " max " |" }' "$OUT/vram-$1.csv" >> "$OUT/vram.md"
}
trap 'kill $SMI 2>/dev/null || true' EXIT
printf "| step | peak VRAM MiB (whole GPU) |\n| --- | --- |\n" > "$OUT/vram.md"
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv > "$OUT/gpu.txt"

# 1. bench
for cfg in "before:--ctx 8192 --plain-grammar --mmap" "lazy:--ctx 8192 --mmap" "after-mmap:--ctx 6144 --mmap" \
           "ctx4096:--ctx 4096 --mmap" "after:--ctx 6144"; do
    name=${cfg%%:*}; flags=${cfg#*:}
    start_vram "bench-$name"
    # shellcheck disable=SC2086
    python3 scripts/bench_llm.py "$MODEL" --gpu-layers -1 --runs 3 $flags > "$OUT/bench-$name.json" 2> "$OUT/bench-$name.err"
    stop_vram "bench-$name"
done
python3 - "$OUT" <<'EOF' | tee "$OUT/bench.md"
import json, os, sys
print("| settings | ctx | grammar | mmap | load s | prompt tok | gen tok/s | s per call (3 runs) | same x3 | peak RAM MB | VRAM MB |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for name in ("before", "lazy", "after-mmap", "ctx4096", "after"):
    with open(os.path.join(sys.argv[1], "bench-%s.json" % name)) as f:
        b = json.load(f)
    print("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
        name, b["ctx"], b["grammar"], b["mmap"], b["load_seconds"], b["prompt_tokens"], b["gen_tokens_per_s"],
        ", ".join(str(x) for x in b["call_seconds"]), b["same_output_every_run"], b["peak_ram_mb"], b["vram_mb"]))
EOF
for name in lazy after-mmap ctx4096 after; do    # the reply is the last line bench_llm writes to stderr
    [ "$(tail -n 1 "$OUT/bench-before.err")" = "$(tail -n 1 "$OUT/bench-$name.err")" ] \
        && echo "bench $name: same reply as before" || echo "bench $name: reply DIFFERS from before"
done | tee -a "$OUT/bench.md"

# 2. judge eval
start_vram judge
for i in 1 2 3; do
    python3 scripts/judge_eval.py --judge llm --out "$OUT/judge-run$i.json" > "$OUT/judge-run$i.txt" 2> "$OUT/judge-run$i.err"
    tail -n 1 "$OUT/judge-run$i.txt"
done
INTERVIEWER_LAZY_GRAMMAR=0 python3 scripts/judge_eval.py --judge llm --out "$OUT/judge-plain.json" \
    > "$OUT/judge-plain.txt" 2> "$OUT/judge-plain.err"
tail -n 1 "$OUT/judge-plain.txt"
stop_vram judge
cmp "$OUT/judge-run1.json" "$OUT/judge-run2.json" && cmp "$OUT/judge-run1.json" "$OUT/judge-run3.json" \
    && echo "judge: 3 runs identical" || echo "judge: runs DIFFER"
cmp "$OUT/judge-run1.json" "$OUT/judge-plain.json" && echo "judge: lazy grammar gives the same results" \
    || echo "judge: lazy grammar DIFFERS from the plain grammar"

# 3. harness
start_vram harness
for i in 1 2 3 4 5 6; do
    for p in genuine injected; do
        python3 -m harness run --cmd "python3 main.py" --candidate candidates/candidate_0$i \
            --script scripts/interviews/ai_only/candidate_0${i}_$p.json --mode ai_only \
            --out "$OUT/ai-0$i-$p" > "$OUT/ai-0$i-$p.log" 2>&1 || true
    done
    python3 -m harness run --cmd "python3 main.py" --candidate candidates/candidate_0$i \
        --script examples/scripts/demo_script.json --mode copilot --out "$OUT/demo-0$i" > "$OUT/demo-0$i.log" 2>&1 || true
done
for c in tests/candidates/own_*; do
    n=$(basename "$c")
    python3 -m harness run --cmd "python3 main.py" --candidate "$c" \
        --script examples/scripts/demo_script.json --mode copilot --out "$OUT/demo-$n" > "$OUT/demo-$n.log" 2>&1 || true
done
stop_vram harness

# 4. rank: the 6 candidates interviewed for one job (as on day 14), then ranked
start_vram rank
for i in 1 2 3 4 5 6; do
    python3 -m harness run --cmd "python3 main.py" --candidate candidates/candidate_0$i \
        --job-description ranking/job_description.md --script scripts/interviews/ranking/candidate_0${i}_genuine.json \
        --mode ai_only --out "$OUT/job-0$i" > "$OUT/job-0$i.log" 2>&1 || true
done
python3 -m harness rank --cmd "python3 main.py" --out "$OUT/rank" --runs "$OUT"/job-0? > "$OUT/rank.log" 2>&1 || true
stop_vram rank
python3 - "$OUT/rank" <<'EOF' | tee "$OUT/rank.md"
import json, os, sys
with open(os.path.join(sys.argv[1], "transcript.json")) as f:
    t = json.load(f)
calls = t["calls"] if isinstance(t, dict) and "calls" in t else t
for c in calls:
    if c.get("method") == "rank":
        print("rank: %.2f s for %d candidates (limit 600 s)" % (c["seconds"], len(c["params"]["reports"])))
EOF

# 5. personas
if [ -z "$SKIP_PERSONAS" ]; then
    start_vram personas
    python3 scripts/persona_eval.py --judge llm --out "$OUT/personas.json" > "$OUT/personas.txt" 2> "$OUT/personas.err" || true
    stop_vram personas
    tail -n 1 "$OUT/personas.txt"
fi

python3 scripts/latency_table.py "$OUT"/ai-*/ "$OUT"/demo-*/ "$OUT"/job-*/ | tee "$OUT/latency.md"
cat "$OUT/vram.md" | tee -a "$OUT/latency.md"
