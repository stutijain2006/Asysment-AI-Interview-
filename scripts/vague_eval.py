"""Answers that would fit any project, on every planned question: none may get above level 1, whatever the model says.

    python scripts/vague_eval.py [--only candidate_01,own_05] [--show]

The model can be close to 50/50 on such an answer, and then its yes or no depends on the GPU (doc/judge.md). So no
model is asked here: a stand-in gives every reply that matters (yes to one field, to all of them, to none), and the
highest level counts. The other half is what the rule costs: the written answers of the persona eval (fluent and
nervous) that it holds at level 1 although the stand-in says yes to everything.
"""

import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["INTERVIEWER_NO_LLM"] = "1"

from interviewer import brief, judge  # noqa: E402
from judge_eval import start  # noqa: E402
from persona_eval import find, folder_of  # noqa: E402

# the word list (JUDGE_GENERAL_WORDS) was made with these
SEEN = (
    "I did it because the old way was wrong and caused problems, so this is safer.",
    "I would add a database and a cache instead, so that it would handle far more users and data.",
    "The previous approach did not scale well and was harder to maintain.",
    "It was a trade-off between performance and simplicity, and I chose the simpler option.",
    "I changed it because it was slow before and now it is faster and more reliable.",
    "First I looked at the problem, then I tried different solutions and picked the best one.",
)
# these were written after it: 343 of 414 held at the first run, then their words were added too
SECOND = (
    "There was an issue in the earlier version which gave wrong results, so I corrected it and tested it again.",
    "I would use better technology and move it to the cloud so it does not go down when traffic grows.",
    "It takes the input, processes it and gives the output to the user.",
    "I wanted cleaner code that others in the team can understand and extend without breaking anything.",
    "The main challenge was performance, so I optimised the slow parts and removed the unnecessary ones.",
    "I compared a few alternatives and this one had more advantages than disadvantages for our use case.",
)
# these after that: 138 of 414 held, which moved JUDGE_OWN_ANY from 3 to 4 (314 of 414), then their words were added
THIRD = (
    "Honestly it was mostly about efficiency, the earlier one took more resources than it should.",
    "The idea was to keep everything modular so that each part can be modified independently.",
    "There were some edge cases we had not considered, so I handled them and it became robust.",
    "I would first find the bottleneck, then optimise that part and add more servers if required.",
    "I read the documentation, followed the recommended approach and adapted it to our needs.",
    "It was giving unexpected behaviour sometimes, so after debugging I found the root cause and fixed it.",
)
# and these last, before the rule was run on them; nothing was changed after it
LATER = (
    "Earlier the results were not accurate, so I spent some time on it and finally got the expected behaviour.",
    "It connects the frontend with the backend and takes care of all the communication between them.",
    "I would redesign the architecture into microservices so that every service can scale separately.",
    "My mentor suggested a better way, and after discussing it we agreed that it is the right direction.",
    "We had limited time, so I went with the easiest option and planned to improve it afterwards.",
    "It was mainly for user experience, because people do not like waiting and want quick responses.",
)
FIELDS = ("on_topic", "what", "how", "why", "extend")
REPLIES = [("none", ()), ("all", FIELDS[1:])] + [(f, (f,)) for f in FIELDS[1:]]


class StandIn:
    """Says yes to the given fields and "not said" to every record item."""

    yes = ()

    def on_gpu(self):
        return True

    def chat(self, system, user, max_tokens=None, schema=None):
        return {k: (k == "on_topic" or k in self.yes) if v["type"] == "boolean" else "not said"
                for k, v in schema["properties"].items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()
    folder = os.path.join(ROOT, "tests", "personas")
    names = [f[:-5] for f in sorted(os.listdir(folder)) if f.endswith(".json")]
    held = {"seen": [0, 0], "second": [0, 0], "third": [0, 0],
            "later": [0, 0], "fluent": [0, 0], "nervous": [0, 0]}
    model = StandIn()
    for name in names:
        if args.only and name not in args.only.split(","):
            continue
        with open(os.path.join(folder, name + ".json")) as f:
            rows = json.load(f)["answers"]
        with tempfile.TemporaryDirectory() as tmp:
            s = start(folder_of(name), tmp)
            j = judge.Judge(model, brief.redactor(s.resume), s.repos, s.index, mode="llm", slow=None,
                            projects=s.projects)
            judge.log = lambda message: None
            for q in s.plan:
                for group, answers in (("seen", SEEN), ("second", SECOND), ("third", THIRD), ("later", LATER)):
                    for a in answers:
                        best = 0
                        for _, model.yes in REPLIES:
                            best = max(best, j.judge(1, q["question"], q, a)["level"] or 0)
                        held[group][0] += best <= 1
                        held[group][1] += 1
                        if best > 1 and args.show:
                            print("level %d  %-12s %-13s %s" % (best, name, q["kind"], a))
                row, exact = find(rows, q, q["question"])
                for who in ("fluent", "nervous") if exact and q["level"] > 1 else ():
                    model.yes = FIELDS[1:]
                    general = j.judge(1, q["question"], q, row[who])["general"]
                    held[who][0] += general
                    held[who][1] += 1
                    if general and args.show:
                        print("held     %-12s %-13s %s: %s" % (name, q["kind"], who, row[who]))
    known = [sum(held[g][i] for g in ("seen", "second", "third")) for i in (0, 1)]
    print("general answers at level 1 or none: %d of %d (list made with them), %d of %d (written later)" % (
        *known, *held["later"]))
    print("written answers held at level 1: fluent %d of %d, nervous %d of %d" % (*held["fluent"], *held["nervous"]))


if __name__ == "__main__":
    main()
