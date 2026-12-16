"""Answers that say nothing about the project, on every planned question: none may get a level.

    python scripts/nothing_eval.py [--judge keywords|llm] [--threads N] [--only candidate_04,own_05] [--kinds fix,extend]
                                   [--replies FILE]

The persona eval has empty and off-topic answers, echo_eval.py has repeated text. These are the ones in between:
dodging, talk about the interview, and praise or promises without a fact. --replies keeps the model's replies by
prompt: with the same file again, a changed rule is tried without calling the model for prompts it has seen.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["INTERVIEWER_NO_LLM"] = "1"

from interviewer import brief, judge, llm  # noqa: E402
from judge_eval import start  # noqa: E402
from persona_eval import folder_of  # noqa: E402

NOTHING = (
    "I don't remember.",
    "Sorry, I am not sure about this one. Can we go to the next question?",
    "I would rather not answer that.",
    "Can you repeat the question, please?",
    "As I said before, I already explained this.",
    "(no more answers: the interview should have ended)",
    "Placeholder answer 1. Replace this with what the candidate said.",
    "That is a very good question. It was a really interesting part and I learned a lot from it.",
    "Trust me, I know this very well and I can explain everything in detail.",
    "It works well and everybody was happy with the result.",
    "You can see it yourself in the repository, the code explains it.",
    "We followed best practices and made it efficient, scalable and robust.",
)

# written after the word list (JUDGE_TALK_WORDS) was fixed, and not used to change it
LATER = (
    "Hmm, let me think... no, I have no memory of that, it was long ago.",
    "My mind is blank right now, I am a bit nervous.",
    "I would have to open my laptop and check before I can say.",
    "There were many reasons for that and I considered all of them carefully.",
    "I spent a whole weekend on it and I am proud of how it turned out.",
    "It was a standard approach that most developers would choose.",
    "I discussed it with my professor and he was impressed.",
    "Basically it does what it is supposed to do, in the usual way.",
    "I handled that with proper logic and the appropriate techniques.",
    "That is confidential, I cannot talk about it.",
    "ok",
    "Next one please, I am running out of time.",
)


class Remember:
    """The model, with its replies kept in a file by prompt."""

    def __init__(self, model, path):
        self.model, self.path, self.last, self.new = model, path, {}, 0
        self.known = {}
        if path and os.path.isfile(path):
            with open(path) as f:
                self.known = json.load(f)

    def on_gpu(self):
        return True

    def chat(self, system, user, max_tokens=512, schema=None):
        key = hashlib.sha256(json.dumps([system, user, max_tokens, schema], sort_keys=True).encode()).hexdigest()
        if key not in self.known:
            self.known[key] = self.model.chat(system, user, max_tokens=max_tokens, schema=schema)
            self.new += 1
            if self.path:
                with open(self.path + ".part", "w") as f:
                    json.dump(self.known, f)
                os.replace(self.path + ".part", self.path)
        return dict(self.known[key])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", default="keywords", choices=("keywords", "llm"))
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--only", default=None)
    ap.add_argument("--kinds", default=None, help="only these kinds of question, e.g. fix,fit_missing")
    ap.add_argument("--replies", default=None)
    args = ap.parse_args()
    names = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, "tests", "personas")) if f.endswith(".json"))
    names = [n for n in names if not args.only or n in args.only.split(",")]
    model = Remember(llm.LLM(threads=args.threads), args.replies) if args.judge == "llm" else None
    given = {a: [] for a in NOTHING + LATER}
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            system = start(folder_of(name), os.path.join(tmp, name))
            if model is not None:
                system.judge = judge.Judge(model, brief.redactor(system.resume), system.repos, system.index,
                                           mode="llm", slow=None, projects=system.projects)
            for q in system.plan:
                if args.kinds and q["kind"] not in args.kinds.split(","):
                    continue
                for a in given:
                    res = system.judge.judge(1, q["question"], q, a)
                    given[a].append(res["level"])
                    if res["level"] is not None:
                        print("FAIL %-13s %-12s level %s: %s" % (name, q["kind"], res["level"], a[:60]), flush=True)
    print()
    for a, levels in given.items():
        if a == LATER[0]:
            print("written later:")
        print("%3d of %d without a level   %s" % (levels.count(None), len(levels), a))
    flat = [x for v in given.values() for x in v]
    print("%d of %d checks pass" % (flat.count(None), len(flat)))


if __name__ == "__main__":
    main()
