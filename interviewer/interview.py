"""The interview state: what to suggest next, follow-ups, and the live notes.

The plan from start() is a queue. After each judged answer the state decides:

- deepen: the answer stayed below the question's level, is not confirmed by the
  history, insists on a claim the repository does not show, or gave nothing. The
  follow-up goes back to `record` and is the next suggestion. At most one per
  question and FOLLOW_UP_MAX per interview, never a follow-up of a follow-up.
- move on: the answer reached the question's level. No follow-up; the area counts
  as clear once it has such an answer and nothing open.
- re-plan: an interviewer's own question that was answered at the level of a
  planned question about the same project and area replaces it.

The budget is MAX_QUESTIONS turns. When the queue is longer than the turns left,
planned questions of clear areas go first, then the lowest weight, but never the
last question of an area that has not been asked yet. No LLM anywhere here.
"""

import re

from . import consistency, judge
from .planner import confirms
from .heuristics import (AREA_CLEAR_MIN_LEVEL, AREA_TRIES, FOLLOW_UP_MAX, JUDGE_HISTORY_KINDS, MUST_ASK,
                         NO_ANSWER_STOP)

MAX_QUESTIONS = 10
AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
SHA = re.compile(r"\b([0-9a-f]{7})[0-9a-f]{0,33}\b")
SUBJECT = re.compile(r'"[^"]{3,150}"')     # the commit subject or claim a planned question quotes


def same_question(a, b):
    """True when two questions share at least half of their words."""
    wa, wb = set(re.findall(r"\w+", (a or "").lower())), set(re.findall(r"\w+", (b or "").lower()))
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.5


# ---- follow-up questions ----

# what a history question's answer is missing, by kind: (wants the reason, wants the history detail)
UNCONFIRMED = {
    "fix": "How did you first notice that bug: what did you see when it happened, and where in the code was "
           "the cause?",
    "revert": "What happened while that change was in, before you reverted it?",
    "decision": "What went wrong with the old way in practice that made you change it?",
    "own_commit": "What did not work at first in that change, and what did you try before the final version?",
}
WANT_HOW = {
    "fix": "What exactly was causing the bug, and what did you change in the code to fix it?",
    "claim": "Which file or commit has that, and how does it work?",
    "credit": "Which files or features did you write yourself, and how do they work?",
    "bulk": "Which parts of that commit did you write first, and how did they work before the rest was added?",
    "team": "Which files are yours, and how does your part work?",
    "own_commit": "Which part of that change was hardest, and how does it work now?",
    "missing_file": "What exactly did that file contain: which functions or settings?",
    "build_error": "What in the code or the setup causes that error, step by step?",
    "how": "Can you walk me through it step by step: what comes in, what happens to it, what comes out?",
}
WANT_WHY = {
    "revert": "What exactly was wrong with that change that made you revert it instead of fixing it?",
    "decision": "What was the problem with the way it worked before, and why did you pick this way over "
                "another?",
    "fit_shown": "Why did you build it this way, and what would you change before using it in production?",
}
WANT_EXTEND = "Which one change would you make first, and what exactly would it fix?"
INSISTS = {
    "claim": "Can you point me to where that is: which file or commit has it?",
    "credit": "Which parts did you write yourself, and which came from the work the README credited before?",
}
STEP_DOWN = {
    1: "In your own words, what does that part of {project} do?",
    2: "Let's take a smaller step: what does that part of {project} do, and how does it work?",
}
# when the answer used a name of the project's code the question did not give (FOLLOW_UP_CODE_NAME), the follow-up
# starts from it: "you mentioned {name}." before the template, or these, which ask about the name itself where the
# template would ask for something the answer already gave (a file, the steps)
NAMED_HOW = "you mentioned {name}. How does it work, step by step: what comes in, what happens to it, what comes out?"
NAMED_WANT_HOW = {
    "how": NAMED_HOW,
    "claim": "you mentioned {name}. Which commit added it, and how does it work?",
    "team": "you mentioned {name}. Which lines of it are yours, and how does your part work?",
}
NAMED_EXTEND = "you mentioned {name}. Which one change would you make there first, and what exactly would it fix?"
NAMED_INSISTS = {
    "claim": "you mentioned {name}. Which commit added it, and which lines of it did you write yourself?",
    "credit": "you mentioned {name}. Did you write it yourself, or did it start from the work the README credited "
              "before?",
}
# kinds whose focus names the part asked about (a requirement, a function, the build), used as the lead
FOCUS_LEAD = ("fit_shown", "how", "build_error", "missing_file")


def _about(q):
    """A short lead naming the commit (with its subject) and the project, so a follow-up reads on its own and
    shares the parent question's words."""
    sha = SHA.search(q.get("key") or "") or SHA.search(q.get("focus") or "")
    project = q.get("project")
    if sha and q.get("kind") in JUDGE_HISTORY_KINDS + ("bulk", "credit"):
        subject = SUBJECT.search(q.get("question") or "")
        return "About commit %s%s%s: " % (sha.group(1), " %s" % subject.group(0) if subject else "",
                                         " in %s" % project if project else "")
    if q.get("kind") == "claim":
        subject = SUBJECT.search(q.get("question") or "")
        if subject:
            return "About the resume claim %s: " % subject.group(0)
    if q.get("kind") in FOCUS_LEAD and q.get("focus"):
        return "About %s: " % q["focus"]
    return "About %s: " % project if project else ""


def _named(q, res):
    """The first name of the code the answer used that the question did not give, or None."""
    asked = q.get("question") or ""
    return next((n for n in res.get("names") or [] if n not in asked), None)


def _ask(q, res, named, text):
    """(question, reason) with the lead: about the answer's own name when there is one, else the template."""
    name = _named(q, res)
    if not name:
        return _about(q) + text, ""
    text = (named or "you mentioned {name}. ").format(name=name) + ("" if named else text)
    lead = _about(q)
    return (lead + text if lead else text[0].upper() + text[1:]), ", from %s, which the answer named" % name


DISAGREES = "In turn %d you said \"%s\", and now \"%s\". Which of %s did you write yourself, and which did someone else?"


def which_is_right(q, res):
    """The follow-up (question, reason) when the answer disagrees with an earlier one about who wrote the project."""
    d = res["disagrees"]
    what = "the parts of %s" % q["project"] if q.get("project") else "the parts"
    return DISAGREES % (d["turn"], judge.clip(d["before"], 90).rstrip("."), judge.clip(d["now"], 90).rstrip("."), what), \
        "it disagrees with the answer in turn %d about who wrote it" % d["turn"]


def follow_up(q, res):
    """(question text, level, why) for a follow-up to a judged answer, or None when the answer is clear."""
    kind, level, got = q.get("kind"), q["level"], res["level"]
    if res["status"] == "error":
        return None
    if res.get("insists") and kind in INSISTS:
        text, about = _ask(q, res, NAMED_INSISTS.get(kind), INSISTS[kind])
        return text, level, "the answer insists on what the repository does not show" + about
    if res["status"] in ("empty", "flagged", "repeat", "nothing", "off_topic", "no_level"):
        if level <= 1:
            return None     # nothing simpler to ask; the area stays open
        if kind in INSISTS:
            return _about(q) + INSISTS[kind], level, "the answer gave no level; the claim is still open"
        step = min(level - 1, 2)
        if kind in JUDGE_HISTORY_KINDS and _about(q):
            return _about(q) + "In your own words, what did that change do?", 1, \
                "the answer gave no level, so the follow-up asks one step lower"
        if kind in ("fit_missing", "extend") and q.get("focus"):
            return "About %s: which part of the code would you change first, and what would you change in it?" % (
                q["focus"]), level, "the answer gave no level, so the follow-up asks for one concrete change"
        if kind in FOCUS_LEAD and _about(q):
            return _about(q) + STEP_DOWN[step].format(project="it").replace("that part of it", "that part"), step, \
                "the answer gave no level, so the follow-up asks one step lower"
        return STEP_DOWN[step].format(project=q.get("project") or "the project"), step, \
            "the answer gave no level, so the follow-up asks one step lower"
    if res.get("unconfirmed") and kind in UNCONFIRMED:
        text, about = _ask(q, res, None, UNCONFIRMED[kind])
        return text, level, \
            "the answer matches nothing the commit message records; a detail of the time can confirm it" + about
    if got is not None and got < level:
        if level >= 4:
            text, about = _ask(q, res, NAMED_EXTEND, WANT_EXTEND)
        elif level == 3:
            text, about = _ask(q, res, None,
                               WANT_WHY.get(kind, "What problem did that solve, and why this way rather than another?"))
        else:
            how = kind if kind in WANT_HOW else "how"
            text, about = _ask(q, res, NAMED_WANT_HOW.get(how), WANT_HOW[how])
        return text, level, "the answer stayed at level %d of a level %d question%s" % (got, level, about)
    return None


NO_LEVEL = {"empty": "no answer", "flagged": "the answer only held text addressed to the AI or a grader, which was "
                                     "left out", "repeat": "it only repeats the question or the job description",
            "nothing": "it says nothing about the project", "off_topic": "off topic", "no_level": "no what, how or why",
            "error": "it could not be judged"}


# ---- the state ----

class Interview:

    def __init__(self, plan, mode="copilot", claims=None, authors=None):
        self.plan = plan            # planned questions, in order; each gets "used" or "skipped"
        self.mode = mode
        self.claims = claims or {}  # project -> checked claims of the brief (evidence already validated)
        self.authors = authors or {}        # project -> names of the repository's other authors
        self.said = {}              # project -> [(turn, statement)]: who wrote what, see consistency.py
        self.turns = []             # {"question", "answer", "plan": q, "judged": res}
        self.pending = None         # the follow-up waiting to be suggested
        self.suggested = None
        self.follow_ups = 0

    # -- what comes next --

    def queue(self):
        return ([self.pending] if self.pending else []) + \
            [q for q in self.plan if not q.get("used") and not q.get("skipped")]

    def asked_areas(self):
        return {t["plan"]["area"] for t in self.turns}

    def unconfirmable(self, x):
        """True for a planned question whose answer can confirm authorship, about a project no such question was
        asked about yet: without it the project can only be Inconclusive, or Author on answers anyone can give
        (Campus Eats of candidate_02: the own commit question was skipped once ownership had two claim answers)."""
        return bool(x["project"]) and confirms(x) and not any(
            t["plan"].get("project") == x["project"] and confirms(t["plan"]) for t in self.turns)

    def clear_areas(self):
        """Areas with a confirmed answer at its question's level (and at least AREA_CLEAR_MIN_LEVEL), and nothing
        insisted on."""
        out = set()
        for area in AREAS:
            rs = [t["judged"] for t in self.turns if t["plan"]["area"] == area]
            done = any(r["level"] is not None and r["level"] >= max(r["question_level"], AREA_CLEAR_MIN_LEVEL)
                       and not r.get("unconfirmed") and not r.get("insists") for r in rs)
            still_open = any(r.get("insists") for r in rs)
            if done and not still_open:
                out.add(area)
        return out

    def trim(self):
        """Skip planned questions until the queue fits in the turns left."""
        left = MAX_QUESTIONS - len(self.turns)
        clear = self.clear_areas()
        while len(self.queue()) > left:
            q = self.queue()
            asked = self.asked_areas()

            def droppable(x):
                if x is self.pending or (self.unconfirmable(x) and not any(
                        y is not x and y["project"] == x["project"] and self.unconfirmable(y) for y in q)):
                    return False
                return x["area"] in asked or any(y is not x and y["area"] == x["area"] for y in q)
            cands = [x for x in q if droppable(x)] or [x for x in q if x is not self.pending] or q
            worst = max(cands, key=lambda x: (x["area"] in clear, -(x.get("weight") or 0), q.index(x)))
            if worst is self.pending:
                self.pending = None
            else:
                worst["skipped"] = "no turns left for it"

    def resolved(self):
        """{area: why} for the areas the interview has enough on; see the ai_only_stop heuristic."""
        clear, queue, out = self.clear_areas(), self.queue(), {}
        for area in AREAS:
            n = sum(1 for t in self.turns if t["plan"]["area"] == area)
            if area in clear:
                out[area] = "clear"
            elif self.pending is not None and self.pending["area"] == area:
                continue
            elif not any(x["area"] == area for x in queue):
                out[area] = "nothing left to ask" if n else "no question for it"
            elif n >= AREA_TRIES:
                out[area] = "asked %d times" % n
        return out

    def stop_reason(self):
        """Why an AI-only interview can end now, or None while it still needs questions."""
        last = [t["judged"]["status"] for t in self.turns[-NO_ANSWER_STOP:]]
        if len(last) == NO_ANSWER_STOP and all(s in ("empty", "flagged") for s in last):
            return "The last %d answers were empty or only text addressed to the AI or a grader." % NO_ANSWER_STOP
        if self.pending is not None:
            return None
        queue = self.queue()
        if any(x["kind"] in MUST_ASK or self.unconfirmable(x) for x in queue):
            return None
        asked = {t["plan"].get("project") for t in self.turns}
        if any(x["project"] and x["project"] not in asked for x in queue):
            return None
        res = self.resolved()
        if len(res) < len(AREAS):
            return None
        return "Every area is resolved (%s)." % ", ".join(
            "%s: %s" % (a.replace("_", " "), res[a]) for a in AREAS)

    def next(self):
        """The next question dict to suggest, or None."""
        if len(self.turns) >= MAX_QUESTIONS:
            return None
        self.trim()
        if self.mode == "ai_only" and self.turns and self.stop_reason():
            self.suggested = None
            return None
        q = self.queue()
        # move on: a waiting follow-up first, then the first question of an area that is not resolved yet (or one
        # that must be asked, or about a project not asked yet); the rest keep their order
        res = self.resolved() if self.turns else {}
        asked = {t["plan"].get("project") for t in self.turns}
        need = [x for x in q if x is self.pending or x["area"] not in res or x["kind"] in MUST_ASK
                or (x["project"] and x["project"] not in asked) or self.unconfirmable(x)]
        self.suggested = (need or q or [None])[0]
        return self.suggested

    def moving_on(self, q):
        """One clause for the reason of a planned question when the last turn finished its area: says the area is
        clear, or that asking more will not help. Empty when nothing was finished."""
        if not self.turns or q is self.pending or q["area"] == self.turns[-1]["plan"]["area"]:
            return ""
        area = self.turns[-1]["plan"]["area"]
        why = self.resolved().get(area)
        if why is None:
            return ""
        name = area.replace("_", " ").capitalize()
        return "%s is clear, moving on. " % name if why == "clear" else \
            "%s is still open, but there is no better question left for it, moving on. " % name \
            if why.startswith("nothing") else "%s was %s without a clear answer, moving on. " % (name, why)

    def on_asked(self, question, own):
        """The question dict the answer is judged with. own(question) builds one for an interviewer's own
        question. A follow-up that was not asked is dropped."""
        s = self.suggested
        if s is not None and same_question(question, s["question"]):
            if s is self.pending:
                self.pending = None
            s["used"] = True
            return s
        self.pending = None
        return own(question)

    def on_judged(self, question, answer, q, res):
        """Store the turn, re-plan, and return the follow-up text or None."""
        turn = len(self.turns) + 1
        self.turns.append({"question": question, "answer": answer, "plan": q, "judged": res})
        self._compare(q, res, turn)
        if q.get("kind") == "own":
            self._replan(q, res, turn)
        self.pending = None
        fu = None
        if not q.get("follow_up_of") and self.follow_ups < FOLLOW_UP_MAX and turn < MAX_QUESTIONS:
            fu = follow_up(q, res)
            if res.get("disagrees"):
                text, why = which_is_right(q, res)
                fu = text, 1, why
                q = {"kind": "disagree", "area": "ownership", "level": 1, "project": q.get("project"),
                     "repo": q.get("repo"), "key": None, "focus": "who wrote what", "points": [], "evidence": []}
        if fu is not None:
            # a follow-up may not take the last turn an area that was never asked still needs
            need = {x["area"] for x in self.queue()} - self.asked_areas()
            if MAX_QUESTIONS - turn - 1 < len(need):
                fu = None
        if fu is None:
            return None
        # the follow-up is judged on the parent's level: a simpler question can still get a full answer
        text, _, why = fu
        quote = [e for e in res["evidence"] if e["type"] == "answer"]
        ev = quote + [e for e in q.get("evidence") or [] if e["type"] != "answer"]
        self.pending = dict(q, question=text, follow_up_of=turn, used=False, skipped=None,
                            reason="Follow-up to turn %d: %s." % (turn, why), evidence=ev)
        self.follow_ups += 1
        return text

    def _compare(self, q, res, turn):
        """Sets res["disagrees"] when the answer says something else about who wrote the project than an earlier
        one: {"turn", "before", "now"}, both exact sentences."""
        project = q.get("project")
        now = consistency.statements(res.get("kept") or "", project or "", self.authors.get(project, ()))
        if q.get("kind") == "disagree":     # the answer that settles it: later answers are compared with this one
            self.said[project] = [(turn, s) for s in now]
            return
        earlier = self.said.setdefault(project, [])
        found = consistency.find([s for _, s in earlier], now)
        if found:
            before = next(n for n, s in earlier if s is found[0])
            res["disagrees"] = {"turn": before, "before": found[0]["quote"], "now": found[1]["quote"]}
            earlier[:] = [x for x in earlier if x[1] is not found[0]]       # one disagreement is reported once
        earlier += [(turn, s) for s in now]

    def _replan(self, q, res, turn):
        """A planned question the interviewer's own question already covered is skipped."""
        if res["level"] is None or res.get("insists"):
            return
        cited = {e.get("commit") for e in q.get("evidence") or [] if e["type"] == "commit"}
        for p in self.plan:
            if p.get("used") or p.get("skipped") or p["project"] != q.get("project") or p["area"] != q["area"]:
                continue
            if res["level"] < p["level"]:
                continue
            if p["kind"] in JUDGE_HISTORY_KINDS and not cited & {e.get("commit") for e in p["evidence"]}:
                continue     # a history question is about one commit; a general answer does not cover it
            p["skipped"] = "covered by the interviewer's question in turn %d" % turn

    # -- live notes --

    def notes(self):
        """Verified / contradicted / unclear. A resume claim the repository contradicts is unclear until an answer
        speaks to it, then contradicted with the answer as conversation evidence; the turn itself stays a turn
        note."""
        out = {"verified": [], "contradicted": [], "unclear": []}
        by_claim = {}
        for t in self.turns:
            if t["plan"].get("kind") == "claim":
                by_claim.setdefault(t["plan"].get("key"), []).append(t["judged"])
        for project in sorted(self.claims):
            for c in self.claims[project]:
                if c.get("status") != "contradicted" or not c.get("evidence"):
                    continue
                text = 'Resume claim about %s, "%s": the repository contradicts it' % (
                    project, judge.clip(c["claim"], 120))
                text += " (%s)." % judge.clip(c["note"].split(";")[0], 160).rstrip(".") if c.get("note") else "."
                ev = list(c["evidence"])
                said = []
                for r in by_claim.get("claim:" + c["claim"], []):
                    quote = [e for e in r["evidence"] if e["type"] == "answer"]
                    if r.get("insists") is False and quote:
                        text += " In turn %d the answer agrees it is not there as written." % r["turn"]
                    elif r.get("insists") and quote:
                        text += " In turn %d the answer still says it is done." % r["turn"]
                    elif quote:
                        text += " Asked in turn %d." % r["turn"]
                    else:
                        continue
                    said += quote
                if said:
                    out["contradicted"].append({"text": text, "evidence": said + ev})
                else:
                    out["unclear"].append({"text": text + " Not discussed in the interview yet.", "evidence": ev})
        for t in self.turns:
            d = t["judged"].get("disagrees")
            if d:
                n = t["judged"]["turn"]
                out["contradicted"].append({
                    "text": "Turns %d and %d disagree about who wrote %s. It changes no level; ask which is right." % (
                        d["turn"], n, t["plan"].get("project") or "the project"),
                    "evidence": [{"type": "answer", "turn": d["turn"], "quote": d["before"]},
                                 {"type": "answer", "turn": n, "quote": d["now"]}]})
        for t in self.turns:
            r, q = t["judged"], t["plan"]
            where = "Turn %d (%s, %s%s)" % (r["turn"], r["area"].replace("_", " "), r.get("project") or "no project",
                                            ", follow-up to turn %d" % q["follow_up_of"] if q.get("follow_up_of")
                                            else ", own question" if q.get("kind") == "own" else "")
            ev = r["evidence"]
            left_out = " A part addressed to the AI or a grader was left out." \
                if r.get("flagged") and r["status"] != "flagged" else ""
            if r.get("insists"):
                out["unclear"].append({"text": "%s: the answer insists on a claim the repository does not show; "
                                               "worth a follow-up." % where, "evidence": ev})
            elif r["level"] and not r.get("unconfirmed") and ev:
                extra = " and agrees with the record" if r.get("matches") else ""
                out["verified"].append({"text": "%s: level %d, %s%s.%s" % (
                    where, r["level"], judge.LEVEL_WORDS[r["level"]], extra, left_out), "evidence": ev})
            elif r["level"]:
                out["unclear"].append({"text": "%s: level %d, but the reason is not confirmed by the history.%s" % (
                    where, r["level"], left_out), "evidence": ev})
            else:
                out["unclear"].append({"text": "%s: no level (%s)." % (where, NO_LEVEL.get(r["status"], r["status"])),
                                       "evidence": ev})
        asked = self.asked_areas()
        for area in AREAS:
            if area not in asked:
                out["unclear"].append({"text": "%s: not asked yet." % area.replace("_", " ").capitalize(),
                                       "evidence": []})
        return out
