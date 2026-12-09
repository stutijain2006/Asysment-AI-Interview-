"""Thin wrapper around llama-cpp-python.

Settings are fixed for reproducibility: greedy decoding (temperature 0), a
fixed seed, and JSON output constrained by a schema so the reply always parses.
The model is loaded lazily so the parts of the system that never need it
(rank, notes, tests) do not pay for it.
"""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.environ.get("INTERVIEWER_MODEL", os.path.join(ROOT, "models", "Qwen3-4B-Q4_K_M.gguf"))

SEED = 1234
CONTEXT = 8192


class LLM:

    def __init__(self, model_path=MODEL_PATH, n_ctx=CONTEXT, gpu_layers=-1, threads=None):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.gpu_layers = gpu_layers
        self.threads = threads
        self._llama = None

    def load(self):
        if self._llama is None:
            from llama_cpp import Llama
            self._llama = Llama(
                model_path=self.model_path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.gpu_layers,
                n_threads=self.threads,
                seed=SEED,
                verbose=False,
            )
        return self._llama

    def on_gpu(self):
        """True when layers are offloaded and this llama.cpp build can use a GPU."""
        if self.gpu_layers == 0:
            return False
        try:
            import llama_cpp
            return bool(llama_cpp.llama_supports_gpu_offload())
        except Exception:
            return False

    def chat(self, system, user, max_tokens=512, schema=None):
        """One chat turn. Returns the parsed object when a schema is given, else the text."""
        kwargs = {}
        if "qwen3" in os.path.basename(self.model_path).lower():
            # Qwen3 is a hybrid thinking model; we want direct answers within 20 s
            user = user + "\n/no_think"
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object", "schema": schema}
        out = self.load().create_chat_completion(
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0.0,
            seed=SEED,
            max_tokens=max_tokens,
            **kwargs
        )
        text = out["choices"][0]["message"]["content"]
        return json.loads(text) if schema is not None else text
