"""Does an answer disagree with an earlier one about who wrote the project?

"I wrote all of it myself" in one turn and "my friend wrote settle.py" in another cannot both be right. Each is
judged on its own against its question, so nothing else would notice. The two sentences are put next to each other:
in the feedback, in the notes (contradicted, both quoted), in the report's summary, and one follow-up asks which is
right. It changes no level and no verdict: people correct themselves, and an honest correction must not cost anything.

Only statements about who wrote something, by fixed patterns (no model): the candidate ("I wrote the parser"), the
candidate and nobody else ("all of it is mine"), or somebody else ("the parser is by Keerthana"). Two statements
disagree only when they are about the same thing: see DISAGREE_SHARE in heuristics.py. Other disagreements (two
different reasons for one change) are not looked for: telling them from an answer that adds something needs
understanding, and a wrong accusation costs more than a missed one.
"""

import re

from .claims import terms
from .heuristics import DISAGREE_SHARE

MADE = r"(?:wrote|written|write|built|build|made|make|coded?|implement(?:ed)?|design(?:ed)?|created?|develop(?:ed)?|programmed)"
PERSON = (r"(?:(?:my|a|an|another|one of my|the other) )?(?:friends?|team ?mates?|classmates?|room ?mates?|batch ?mates?|"
          r"brother|sister|senior|partner|colleagues?|cousin|someone else|somebody else|another (?:person|student|guy)|"
          r"other (?:people|person|members?))")
CLAUSE = re.compile(r"\s*(?:[,;:]|\.\s|\bbut\b|\bwhile\b|\band (?=i\b|my\b)|\bso\b|\bbecause\b)\s*", re.IGNORECASE)
MINE = re.compile(r"\bi (?:have |had |also |just |myself |really |actually )*%s\b|\b(?:is|was|are|were) (?:all |only |"
                  r"entirely |completely )*(?:mine\b|my own\b(?! (?:idea|version)))|\b%s by (?:me|myself)\b" % (MADE, MADE),
                  re.IGNORECASE)
NOT_MINE = re.compile(r"\b(?:is|was|are|were) ?(?:not|n'?t) (?:mine|my (?:own )?(?:work|code|part)|(?:%s )?by me)\b"
                      % MADE, re.IGNORECASE)
# "I did not write it" alone often means that it is not there yet (the Redis cache of Jotter API), so it only counts
# in a sentence that names somebody else
DID_NOT = re.compile(r"\bi (?:did not|didn'?t|never|have not|haven'?t) (?:really |actually |even )*%s\b" % MADE,
                     re.IGNORECASE)
# everything, with no part named: "I wrote all of it", "all by myself", "nobody helped me"
ALL = re.compile(r"\b(?:all|everything|every (?:file|line|part)|whole|entire(?:ly)?|complete(?:ly)?|alone|on my own|"
                 r"by myself|solo|nobody|no one)\b", re.IGNORECASE)
NOBODY = re.compile(r"\b(?:nobody|no ?one)(?: else)? (?:helped|wrote|%s|worked)" % MADE, re.IGNORECASE)
# words that say "the project" and name no part of it
WHOLE = set(terms("project code file files line lines part parts work program repository repo myself help helped "
                  "alone everything nobody friend nothing whole entire complete entirely completely"))


def _others(names):
    """The pattern for "somebody else wrote it": a person, or one of the other authors of the repository."""
    who = PERSON
    if names:
        who = r"(?:%s|%s)" % (PERSON, "|".join(re.escape(n) for n in sorted(names)))
    return re.compile(r"\b%s(?: \w+)? (?:also |actually |had |has )?%s\b|\b%s (?:entirely |mostly |actually )?by %s\b|"
                      r"\b(?:is|was|are|were) (?:from )?%s(?:'s)?\s*$" % (who, MADE, MADE, who, who), re.IGNORECASE)


def statements(text, project="", names=()):
    """[{"by": "me" | "other", "all": bool, "about": set of stems, "quote": sentence}] of one answer. quote is an
    exact substring of text; names: first and last names of the repository's other authors."""
    out = []
    others = _others([n.lower() for n in names if len(n) >= 3])
    someone = re.compile(r"\b(?:%s)\b" % "|".join([PERSON] + [re.escape(n) for n in sorted(names)]), re.IGNORECASE)
    skip = WHOLE | set(terms(project)) | {w for n in names for w in terms(n)}
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        for clause in CLAUSE.split(sentence):
            if clause.strip().endswith("?"):
                continue
            clause = clause.strip(" .!")
            if NOT_MINE.search(clause) or (DID_NOT.search(clause) and someone.search(sentence)) or (others.search(clause) and not NOBODY.search(clause)):
                by = "other"
            elif MINE.search(clause) or NOBODY.search(clause) or re.search(r"\b(?:alone|by myself|on my own)\b", clause, re.I):
                by = "me"
            else:
                continue
            about = {t for t in terms(re.sub(PERSON, " ", clause, flags=re.IGNORECASE)) if t not in skip}
            out.append({"by": by, "all": by == "me" and not about and bool(ALL.search(clause)), "about": about,
                        "quote": sentence.strip()})
    return out


def disagree(a, b):
    """True when two statements name different authors for the same thing."""
    if a["by"] == b["by"]:
        return False
    mine, other = (a, b) if a["by"] == "me" else (b, a)
    if mine["all"]:
        return True
    least = min(len(mine["about"]), len(other["about"]))
    return least > 0 and len(mine["about"] & other["about"]) > DISAGREE_SHARE * least


def find(earlier, now):
    """The first (earlier statement, statement now) that disagree, or None. earlier: oldest first."""
    for a in earlier:
        for b in now:
            if disagree(a, b):
                return a, b
    return None
