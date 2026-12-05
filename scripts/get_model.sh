#!/bin/sh
# Download the pinned model into models/ and check its hash.
# Same file, revision and sha256 as in the Dockerfile.
set -e

REPO=Qwen/Qwen3-4B-GGUF
REV=bc640142c66e1fdd12af0bd68f40445458f3869b
FILE=Qwen3-4B-Q4_K_M.gguf
SHA=7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5

cd "$(dirname "$0")/.."
mkdir -p models
if [ ! -f "models/$FILE" ]; then
    curl -fL -o "models/$FILE" "https://huggingface.co/$REPO/resolve/$REV/$FILE"
fi
echo "$SHA  models/$FILE" | sha256sum -c -
