# syntax=docker/dockerfile:1.7
#
#   docker build -t submission .
#
# Two stages: llama-cpp-python is compiled with CUDA in the devel image, then
# only the wheel goes into the smaller runtime image. Base images are pinned by
# tag and digest, Python packages by exact version, the model by revision and
# sha256. git and the other apt packages come from the pinned Ubuntu release
# without exact versions (old versions get removed from the mirrors).

# ---- build stage ----
FROM nvidia/cuda:12.4.1-devel-ubuntu22.04@sha256:da6791294b0b04d7e65d87b7451d6f2390b4d36225ab0701ee7dfec5769829f5 AS build

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip python3-dev build-essential git \
    && rm -rf /var/lib/apt/lists/*

# T4 = compute capability 7.5. GGML_NATIVE off so the CPU code does not
# depend on the machine the image was built on.
ENV CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=75 -DGGML_NATIVE=off"
COPY requirements.txt /tmp/requirements.txt
# scikit-build runs cmake --build on one core unless told otherwise
RUN CMAKE_BUILD_PARALLEL_LEVEL=$(nproc) pip3 wheel --no-cache-dir -w /wheels -r /tmp/requirements.txt

# ---- runtime stage ----
FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip git libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory '*'

COPY --from=build /wheels /wheels
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir --no-index --find-links /wheels -r /tmp/requirements.txt \
    && rm -rf /wheels /tmp/requirements.txt

# Model: Qwen3-4B, Q4_K_M (see doc/model_choice.md). The file name keeps
# "qwen3" in it because llm.py uses that to switch thinking off.
ADD --checksum=sha256:7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5 \
    https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf \
    /app/models/Qwen3-4B-Q4_K_M.gguf

WORKDIR /app
COPY interviewer /app/interviewer
COPY main.py /app/main.py

ENV INTERVIEWER_MODEL=/app/models/Qwen3-4B-Q4_K_M.gguf \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# requests on stdin, replies on stdout, logs on stderr
ENTRYPOINT ["python3", "/app/main.py"]
