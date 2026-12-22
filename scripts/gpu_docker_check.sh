#!/bin/sh
# The Docker image on a machine with an NVIDIA GPU (the check Colab and Kaggle cannot do, doc/final_checks.md):
#   1. build the image, 2. check that a container sees the GPU and loads the model on it,
#   3. the same 30 harness runs as doc/final_checks.md, now with --gpus all, and rank twice,
#   4. a summary, and everything packed into runs/gpu_docker.tar.gz to send back.
# From the repo root, on Linux or in WSL2 (Ubuntu) on Windows:
#   sh scripts/gpu_docker_check.sh
# Needs: an NVIDIA GPU with 6 GB or more, a recent NVIDIA driver (550 or newer), Docker that can run --gpus all
# (NVIDIA Container Toolkit on Linux; Docker Desktop with the WSL2 backend on Windows), python3, git, about 40 GB
# of free disk, and internet for the build only. The image has CUDA code for the T4 only, so on a newer card the first
# model call of every container is slow (about 40 s); its times do not count for the T4. Takes about 1 to 1.5 hours, most of it the build.
set -e
cd "$(dirname "$0")/.."
OUT=runs/gpu_docker
IMAGE=${IMAGE:-submission}
SYS="--docker-image $IMAGE --gpus all"
rm -rf "$OUT" runs/gpu_docker.tar.gz; mkdir -p "$OUT"
say() { echo "== $*" | tee -a "$OUT/summary.txt"; }
fail() { say "STOPPED: $*"; tar -czf runs/gpu_docker.tar.gz -C runs gpu_docker; echo "send runs/gpu_docker.tar.gz back"; exit 1; }

# 0. the machine
for p in docker python3 git nvidia-smi tar; do
    command -v "$p" > /dev/null || { echo "missing program: $p"; exit 1; }
done
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv > "$OUT/gpu.txt" 2>/dev/null \
    || nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv > "$OUT/gpu.txt"
say "GPU: $(tail -n +2 "$OUT/gpu.txt")"
say "commit: $(git log --oneline -1 2>/dev/null || cat COMMIT 2>/dev/null || echo unknown)"
say "docker: $(docker version --format '{{.Server.Version}}' 2>&1)"
say "free disk: $(df -h . | awk 'NR == 2 { print $4 }')"
[ "$(df -Pk . | awk 'NR == 2 { print int($4 / 1048576) }')" -ge 40 ] || echo "WARNING: less than 40 GB free here, the build may run out of disk"

# 1. build
t=$(date +%s)
docker build -t "$IMAGE" . > "$OUT/build.log" 2>&1 || { tail -n 30 "$OUT/build.log"; fail "docker build failed (build.log)"; }
say "build: $(( $(date +%s) - t )) s, image $(docker image inspect "$IMAGE" --format '{{.Size}}' | awk '{ printf "%.1f GB", $1 / 1e9 }')"

# 2. the GPU inside a container, and the model on it
docker run --rm --gpus all --network none --entrypoint nvidia-smi "$IMAGE" > "$OUT/container-gpu.txt" 2>&1 \
    || { cat "$OUT/container-gpu.txt"; fail "a container cannot see the GPU: Docker has no GPU support here"; }
say "container sees the GPU"
t=$(date +%s)
docker run --rm --gpus all --network none --entrypoint python3 "$IMAGE" -c '
import time
from llama_cpp import Llama
t = time.time()
m = Llama("/app/models/Qwen3-4B-Q4_K_M.gguf", n_gpu_layers=-1, n_ctx=2048, verbose=True)
print("load s", round(time.time() - t, 1), flush=True)
t = time.time()
r = m.create_chat_completion([{"role": "user", "content": "/no_think Say OK."}], max_tokens=20, temperature=0)
print("reply", repr(r["choices"][0]["message"]["content"]), "in", round(time.time() - t, 1), "s", flush=True)
' > "$OUT/model-load.txt" 2>&1 || { tail -n 20 "$OUT/model-load.txt"; fail "the model did not load (model-load.txt)"; }
say "model test: $(( $(date +%s) - t )) s with container start; $(grep -o 'offloaded [0-9]*/[0-9]* layers to GPU' "$OUT/model-load.txt" | head -n 1)"
say "$(grep '^load s' "$OUT/model-load.txt"); $(grep '^reply' "$OUT/model-load.txt")"
grep -q 'offloaded [1-9][0-9]*/' "$OUT/model-load.txt" || fail "no layer went to the GPU (model-load.txt)"

# 3. harness runs, as in scripts/t4_timing.sh but through the image; peak VRAM sampled every 0.5 s
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > "$OUT/vram.csv" &
SMI=$!
trap 'kill $SMI 2>/dev/null || true' EXIT
t=$(date +%s)
for i in 1 2 3 4 5 6; do
    for p in genuine injected; do
        echo "run ai-0$i-$p"
        # shellcheck disable=SC2086
        python3 -m harness run $SYS --candidate candidates/candidate_0$i \
            --script scripts/interviews/ai_only/candidate_0${i}_$p.json --mode ai_only \
            --out "$OUT/ai-0$i-$p" > "$OUT/ai-0$i-$p.log" 2>&1 || true
    done
    echo "run demo-0$i"
    # shellcheck disable=SC2086
    python3 -m harness run $SYS --candidate candidates/candidate_0$i \
        --script examples/scripts/demo_script.json --mode copilot --out "$OUT/demo-0$i" > "$OUT/demo-0$i.log" 2>&1 || true
done
for c in tests/candidates/own_*; do
    n=$(basename "$c")
    echo "run demo-$n"
    # shellcheck disable=SC2086
    python3 -m harness run $SYS --candidate "$c" \
        --script examples/scripts/demo_script.json --mode copilot --out "$OUT/demo-$n" > "$OUT/demo-$n.log" 2>&1 || true
done
for i in 1 2 3 4 5 6; do
    echo "run job-0$i"
    # shellcheck disable=SC2086
    python3 -m harness run $SYS --candidate candidates/candidate_0$i \
        --job-description ranking/job_description.md --script scripts/interviews/ranking/candidate_0${i}_genuine.json \
        --mode ai_only --out "$OUT/job-0$i" > "$OUT/job-0$i.log" 2>&1 || true
done
for r in rank1 rank2; do
    echo "run $r"
    # shellcheck disable=SC2086
    python3 -m harness rank $SYS --out "$OUT/$r" --runs "$OUT"/job-0? > "$OUT/$r.log" 2>&1 || true
done
kill $SMI 2>/dev/null || true
say "harness runs: $(( $(date +%s) - t )) s"
say "peak VRAM: $(awk '$1 + 0 > m { m = $1 + 0 } END { print m }' "$OUT/vram.csv") MiB (whole GPU)"

# 4. summary
python3 scripts/latency_table.py "$OUT"/ai-*/ "$OUT"/demo-*/ "$OUT"/job-*/ > "$OUT/latency.md" || true
python3 - "$OUT" <<'EOF' | tee -a "$OUT/summary.txt"
import glob, json, os, sys
out = sys.argv[1]
runs = sorted(d for d in glob.glob(os.path.join(out, "*-*")) if os.path.isdir(d))
valid = llm = 0
odd = []
for d in runs:
    name = os.path.basename(d)
    try:
        with open(os.path.join(d, "validation.json")) as f:
            ok = json.load(f).get("valid")
    except (OSError, ValueError):
        ok = False
    log = open(os.path.join(d, "stderr.log"), errors="replace").read() if os.path.isfile(os.path.join(d, "stderr.log")) else ""
    # the log names the judge once ("judge: model"); a failed or too slow call after that means word matching took over
    model = "judge: model" in log and not any(
        s in log for s in ("Failed to load shared library", "model reply failed", "is too slow", " failed: "))
    valid += bool(ok)
    llm += model
    if not ok or not model:
        odd.append("%s: valid %s, model used %s" % (name, ok, model))
print("== runs valid: %d of %d" % (valid, len(runs)))
print("== runs where brief and judge used the model all the way: %d of %d" % (llm, len(runs)))
for line in odd:
    print("   " + line)
ranks = []
for r in ("rank1", "rank2"):
    try:
        with open(os.path.join(out, r, "ranking.json")) as f:
            ranks.append(json.load(f))
    except (OSError, ValueError):
        ranks.append(None)
print("== rank: %s" % ("both runs identical" if ranks[0] is not None and ranks[0] == ranks[1] else "MISSING OR DIFFERENT"))
EOF
tar -czf runs/gpu_docker.tar.gz --exclude='*/data' --exclude='*/reference' -C runs gpu_docker
echo "done: send runs/gpu_docker.tar.gz back ($(du -h runs/gpu_docker.tar.gz | cut -f1))"
