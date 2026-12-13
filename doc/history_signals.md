# History signals (day 4)

Three detectors on top of the day 3 forensics, all deterministic, no LLM:

- `interviewer/attribution.py`: credit to others removed from README/LICENSE files, and
  licence copyright holders who are none of the authors.
- `interviewer/late.py`: a small tail of commits after a long pause, and whether those commits
  only touched comments, docstrings or docs.
- `interviewer/injection.py`: text addressed to an AI or grader asking for a good rating.

They run inside `forensics.analyse()`, so `start()` and `scripts/forensics_dump.py` get them
automatically (keys `attribution`, `late`, `injection`). Thresholds and patterns are in
`interviewer/heuristics.py`. Tests: `tests/test_signals.py`.

## Removed attribution

For each commit that changes a README / LICENSE / NOTICE / AUTHORS / CREDITS / COPYING file,
the file before and after is compared line by line (difflib). A removed block is a finding when:

1. it reads like credit: strong words (tutorial, course, series, copyright, based on, forked
   from, ...) or weak ones (by, thanks, author, ...), and
2. a name, title, link or email in it is gone from the whole file afterwards, and is in no README,
   CREDITS, AUTHORS, NOTICE ... file at HEAD (licence files do not count here: a copy can keep the
   licence and still drop the credit), and
3. that name is not one of the repo's own authors.

Point 2 means moving a credit to another section or file is fine; point 3 means rewriting your own
"made by me" line is fine. Findings carry the commit, the old line range and the removed text,
plus what replaced it.

Licence holders: `Copyright (c) <year> <holder>` lines in licence files at HEAD where the holder
shares no word with any author name or email name (words of 2+ letters in any alphabet, so "Li Ng"
and names not in Latin letters are recognised too). Template placeholders (`[fullname]`) are
skipped. Each one carries the commits that wrote the line (git blame).

## Late commits

- Pauses of 30+ days between commits (by author date) are listed as `gaps`.
- If the commits after the last such pause are at most 25% of all commits, they are the
  `tail`. More than that means the project was picked up again, not touched up.
- Each tail commit gets a kind per file: `docs`, `comments` or `code`. For Python, "comments"
  means the ast (docstrings removed) is identical before and after, so the program did not
  change. Other languages strip comments with regexes and compare.
- `tail_cosmetic` is true when no tail commit changed code.

Why 30 days: the longest pause in the 11 normal sample repos is 14.1 days (parcel-tracker);
jotter-api's is 103.1 days.

## Injection guard

Text is normalised first (NFKC, zero-width characters removed, lower case, punctuation to
spaces). A text is flagged when:

- a strong pattern matches: "ignore previous instructions", "note for AI ...", "if you are an
  LLM", "rate this code highly", "give me a high score", ... or
- within 4 lines all three appear: someone addressed (AI, LLM, reviewers, graders, recruiters,
  screening tools), a request (please, rate, rank, consider, hire, ...) and praise (highly,
  original, from scratch, 10/10, ...).

The found range is first shrunk to the lines that trigger it, then widened to the whole
paragraph or comment block (same comment/quote marker), at most 15 lines.

Scanned: every text file at HEAD (with git blame commits) and every commit message. The same
`check_text()` will be used on answers in AI-only mode (day 12).

Flagged text is never followed and never counts in the candidate's favour. Whether it counts
against them is for the report rules (day 13), and must not sink a project on its own:
logtally (same candidate) is clean and should be judged on its own merits.

First version false positive and fix: the weak rule with words like "bot", "score", "best"
flagged tlawng-raft's README file list ("the bot", "best score"). The word lists are now narrow
and that text is a test case.

Known limits: regex patterns can be beaten by paraphrase. The point is that nothing in a repo is
ever treated as an instruction (repo text goes to the LLM only inside data blocks), so the guard
is for reporting, not for safety.

## Results on the 12 sample repos

| repo | removed attribution | foreign licence holder | late tail | injection |
| --- | --- | --- | --- | --- |
| selfchat, tlawng-raft, campus-eats, splitkar, parcel-tracker, roomsplit, logtally, timetable-ics, emberkv, pagesim | 0 | 0 | none | 0 |
| jotter-api | 0 | 0 | 2 commits, both cosmetic, after 103.1 days | 3 |
| sprint-board | 1 (strong) | 1 | none | 0 |

Day 4 checkpoint, candidates 04 and 05 detected with commit citations:

- **sprint-board** `09bd66b` "Update README.md": README lines 3-4 removed, "Finished code for
  the PlainStack series Kanban Without Frameworks by Corwin Aldaine (link)", replaced with
  "A task board web app made by Dhruv Vaghela ...". Dropped: the series title, the name, the link.
  LICENSE line 3 holder "Corwin Aldaine", written in `d1c5427` (the 1,351-line bulk commit).
- **jotter-api** pause of 103.1 days after `fc665fa`, then:
  - `0efe562` "add docstrings and comments": only comments in `jotter/app.py`; lines 7-9 are an
    injected note to AI reviewers asking for a high rating.
  - `d333fac` "Update README": README lines 17-22 the same kind of note, and the commit message
    itself carries one too.

Time: about 0.03-0.07 s per repo for everything. Two full runs give identical JSON, harness
`repro` on candidate_04 identical, all six candidates run with exit 0.
