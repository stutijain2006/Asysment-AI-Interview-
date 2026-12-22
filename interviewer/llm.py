"""Thin wrapper around llama-cpp-python.

Settings are fixed for reproducibility: greedy decoding (temperature 0), a
fixed seed, and JSON output constrained by a schema so the reply always parses.
The model is loaded lazily so the parts of the system that never need it
(rank, notes, tests) do not pay for it. The grammar is checked lazily too
(LazyGrammar): the same tokens, without a pass over the whole vocabulary for
every output token (doc/latency.md).
"""

import ctypes
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.environ.get("INTERVIEWER_MODEL", os.path.join(ROOT, "models", "Qwen3-4B-Q4_K_M.gguf"))

SEED = 1234
# Tokens the model can hold (prompt + reply). The longest prompt of 30 persona interviews is 1,142 tokens (a judge
# call), the longest reply may be 550 (a brief call). The judge's caps (heuristics "model_limits") allow about 4,000
# with code at 3.2 characters a token, as in the sample repos, and about 5,500 for dense minified code. 6144 holds
# that; each 1024 tokens of context cost 144 MiB of KV cache for Qwen3-4B, so it saves 0.3 GB against 8192. A prompt
# that still does not fit raises, and the judge and brief fall back as for any failed call (doc/latency.md).
CONTEXT = int(os.environ.get("INTERVIEWER_CONTEXT", "6144"))
# "0" turns the lazy grammar off (for timing it against the plain one)
LAZY_GRAMMAR = os.environ.get("INTERVIEWER_LAZY_GRAMMAR", "1") != "0"
# The model file is read, not mapped: on the T4 the weights go to VRAM either way, and without the map the
# process keeps 909 MB of RAM instead of 2,744, at the same speed and with the same replies (doc/latency.md).
# "1" maps it again.
MMAP = os.environ.get("INTERVIEWER_MMAP", "0") == "1"


class LazyGrammar:
    """A grammar sampler that checks the greedy token first and the whole vocabulary only when that token is not
    allowed (as llama.cpp's own common sampler does). llama-cpp-python applies the grammar to all ~151k tokens of
    the vocabulary at every step, about 44 ms per output token on the T4 run of day 2 (doc/model_choice.md).

    With greedy decoding the result is the same token: if the best token overall is allowed, it is also the best
    allowed one; if not, the grammar is applied to everything as before."""

    def __init__(self, model, grammar):
        import llama_cpp
        import numpy as np
        self._lc, self._np = llama_cpp, np
        self.grammar = llama_cpp.llama_sampler_init_grammar(
            model.vocab, grammar._grammar.encode("utf-8"), grammar._root.encode("utf-8"))
        self.one = (llama_cpp.llama_token_data * 1)()
        self.one_arr = llama_cpp.llama_token_data_array(self.one, 1, -1, False)
        self.steps = self.full = 0

        def apply(_smpl, cur_p):
            arr = cur_p.contents
            data = np.ctypeslib.as_array(arr.data, shape=(arr.size,))
            best = data[int(np.argmax(data["logit"]))]
            self.one[0].id, self.one[0].logit, self.one[0].p = int(best["id"]), float(best["logit"]), 0.0
            self.one_arr.data, self.one_arr.size, self.one_arr.selected, self.one_arr.sorted = self.one, 1, -1, False
            llama_cpp.llama_sampler_apply(self.grammar, ctypes.byref(self.one_arr))
            self.steps += 1
            if self.one[0].logit == float("-inf"):
                self.full += 1
                llama_cpp.llama_sampler_apply(self.grammar, cur_p)

        def accept(_smpl, token):
            llama_cpp.llama_sampler_accept(self.grammar, token)

        def reset(_smpl):
            llama_cpp.llama_sampler_reset(self.grammar)

        self._refs = (llama_cpp.llama_sampler_i_apply(apply), llama_cpp.llama_sampler_i_accept(accept),
                      llama_cpp.llama_sampler_i_reset(reset))
        iface = llama_cpp.llama_sampler_i()
        iface.name = llama_cpp.llama_sampler_i_name(0)
        iface.apply, iface.accept, iface.reset = self._refs
        iface.clone = llama_cpp.llama_sampler_i_clone(0)
        iface.free = llama_cpp.llama_sampler_i_free(0)
        self._iface = iface
        self.sampler = llama_cpp.llama_sampler()
        self.sampler.iface = ctypes.pointer(iface)
        self.sampler.ctx = None

    def __del__(self):
        if getattr(self, "grammar", None) is not None:
            self._lc.llama_sampler_free(self.grammar)
            self.grammar = None


def lazy_grammar(llama):
    """Replace the sampler setup of one Llama object: penalties, LazyGrammar, greedy, for greedy calls with a
    grammar; anything else as before."""
    from llama_cpp import _internals
    import llama_cpp
    original = llama._init_sampler
    llama.lazy = []

    def init_sampler(**kw):
        grammar = kw.get("grammar")
        if grammar is None or kw.get("temp") != 0.0 or kw.get("logits_processor") is not None \
                or kw.get("mirostat_mode"):
            return original(**kw)
        try:
            return lazy_chain(kw, grammar)
        except Exception as exc:     # another llama-cpp-python version: its own sampling, same tokens
            sys.stderr.write("lazy grammar not used: %s\n" % exc)
            return original(**kw)

    def lazy_chain(kw, grammar):
        chain = _internals.LlamaSampler()
        chain.add_penalties(n_vocab=llama._n_vocab, penalty_last_n=llama.last_n_tokens_size,
                            penalty_repeat=kw.get("repeat_penalty", 1.0),
                            penalty_freq=kw.get("frequency_penalty", 0.0),
                            penalty_present=kw.get("presence_penalty", 0.0))
        lazy = LazyGrammar(llama._model, grammar)
        llama_cpp.llama_sampler_chain_add(chain.sampler, ctypes.pointer(lazy.sampler))
        # the chain must not free a sampler it did not make (see _internals.LlamaSampler.add_custom)
        chain.custom_samplers.append((llama_cpp.llama_sampler_chain_n(chain.sampler) - 1, lazy))
        chain.add_greedy()
        llama.lazy.append(lazy)
        del llama.lazy[:-1]
        return chain

    llama._init_sampler = init_sampler


def tokens(model):
    """"prompt+output" tokens of the model's last call, for the logs ("?" for a stand-in without counts)."""
    last = getattr(model, "last", None) or {}
    return "%s+%s" % (last.get("prompt_tokens", "?"), last.get("output_tokens", "?"))


def peak_ram():
    """"peak RAM N MB": the resident memory high-water mark of this process, for the logs (Linux reports kB).
    git runs in child processes, which are small and not counted."""
    import resource
    return "peak RAM %d MB" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


class LLM:

    def __init__(self, model_path=MODEL_PATH, n_ctx=CONTEXT, gpu_layers=-1, threads=None, lazy=LAZY_GRAMMAR,
                 mmap=MMAP):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.lazy = lazy
        self.mmap = mmap
        self.gpu_layers = gpu_layers
        self.threads = threads
        self._llama = None
        self.last = {}          # tokens and seconds of the last call, for the logs

    def load(self):
        if self._llama is None:
            from llama_cpp import Llama
            self._llama = Llama(
                model_path=self.model_path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.gpu_layers,
                n_threads=self.threads,
                seed=SEED,
                use_mmap=self.mmap,
                verbose=False,
            )
            if self.lazy:
                lazy_grammar(self._llama)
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
        t0 = time.monotonic()
        llama = self.load()
        # Forget the previous call. llama-cpp-python would evaluate only the tokens after the part two prompts share,
        # and on a GPU the numbers then depend a little on what was asked before: on the T4 3 of 205 repeated prompts
        # got another reply, one of them another level (doc/latency.md). An answer's level may depend only on itself.
        llama.reset()
        out = llama.create_chat_completion(
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0.0,
            seed=SEED,
            max_tokens=max_tokens,
            **kwargs
        )
        text = out["choices"][0]["message"]["content"]
        usage = out.get("usage") or {}
        self.last = {"prompt_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                     "seconds": round(time.monotonic() - t0, 2)}
        return json.loads(text) if schema is not None else text
