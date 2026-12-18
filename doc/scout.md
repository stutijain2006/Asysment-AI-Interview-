# Candidate search: the bonus (day 19)

A separate program, the only part of the project that uses the internet. It never runs during the
interviews and the interviews never import it.

```
python3 -m scout --jd JOB.md --out runs/scout/NAME [--offline] [--exclude LOGINS.txt] [--today YYYY-MM-DD]
                 [--all] [--no-interviews]
```

Code: `scout/jdcheck.py` (vague or not, requirements), `scout/search.py` (GitHub searches),
`scout/github.py` (API client), `scout/verify.py` (checks each account), `scout/prep.py` (the
interview plan for a verified account), `scout/__main__.py` (the run), all thresholds with their
reasons in `scout/rules.py` (`RULES`, also written to `requirements.json`). Tests:
`tests/test_scout.py` (28, no network: GitHub is a fake and the repositories are the sample
bundles). `scripts/scout_audit.py` is the tool used to check the checks by hand (below). `scout/advice.py`
says what a refused JD could ask for instead.

Output in the `--out` folder: `requirements.json` (the JD check), `shortlist.json` and `shortlist.md`
(best first, with reasons and links), `interviews/LOGIN.md` and `.json` for every verified account
(the questions to ask it, see step 5), `cache/` (what was read from the API, and the commit each
repository was read at). `--all` checks every account found instead of stopping at 5 verified; it
is there to check the checks. Exit code 3 when the JD is refused, 2 when GitHub stopped the run before
any account was checked.

## Pipeline

1. **Vague or not.** The interviews' JD parser (`interviewer/jd.py`) reads the requirements and
   whether each is a must-have or a nice-to-have. A requirement is **concrete** when the interviews'
   own detectors can look for it in code (`relevance.probes_for`: a language, a tool of `TECH`, or a
   skill of `CONCEPTS` such as testing, SQL, an HTTP API, debugging). The rest is kept apart as "not
   checkable in code, left to the interview", and trait words ("passionate", "team player",
   "rockstar") are named. The JD is **refused** when fewer than 2 requirements are concrete or no
   must-have is: the search could not tell candidates apart. The reply gives every reason, and
   `refusal.md` proposes what the ad could ask for instead (see "Helping with a refused JD" below).
2. **Search.** GitHub repository search, at most 3 queries, from most to least specific: the tools
   the JD names (or the search word of a skill: "api", "sql", "cache" ...), in its main language
   (the language most must-haves name; none for a JD that hires for no language), then the language
   alone. Every query keeps to repositories one person could have written and someone still works
   on: not forks, not archived, public, 20 KB to 50 MB, under 500 stars, pushed in the last year.
   Repositories owned by organizations are skipped. Accounts are ordered by how many queries found
   them, then by the most specific query that did, then by recent activity.
3. **Verify.** For each account, up to 2 of its found repositories are cloned and read by the
   interviews' evidence engine (forensics, code index, relevance detectors). The account's commits
   come from the GitHub API by login (`/repos/{repo}/commits?author=login`), not from e-mail
   addresses. Commits made with the account's GitHub no-reply address, or with a git name equal to
   the login, are the account's too. A repository counts for the account only when:
   - the account wrote at least 50% of all lines ever added (lines added by bots such as
     `github-actions[bot]` are left out of the total),
   - no single commit of the account brought 80% or more of them (code that arrived in one piece
     shows nothing about who wrote it, as with a bulk commit in the interviews),
   - no commit removed credit to another author: a strong sign, and a credit line ("based on",
     "copyright", "chapter 11 of the book ... by", "tutorial", "course") that lost a name other
     than the account's. Any other rewrite of README or licence text is a note to read.

   Then each concrete requirement is shown, partly shown or missing by the same detectors as in the
   interviews, with links to the file and lines at the commit that was read. Links into vendored
   code, lock files, tool settings and data files are left out; a language is linked to a file in
   that language. A requirement that only such files show counts as partly shown. An account is
   **verified** when at least one repository counts and its code shows at least one must-have.
   Checking stops at 5 verified accounts or 16 checked.
4. **Short list.** Verified first, then more must-haves shown, more nice-to-haves, found by more
   searches, then the login. Every entry has its reasons: what was found where, or why the account
   is not verified. Text addressed to automated readers is a note for the reader of the list (see
   below), never a reason by itself.

5. **Interview plan.** For each verified account, the interviews' planner (`interviewer/planner.py`)
   runs on the repositories that counted, at the same commits, before the clones are deleted. There
   is no resume, so there are no claims to check; the plan asks what the project does, how its main
   code works, about the account's own commits (fixes, changes of approach, the hard part of a
   commit), what the job wants that the code shows or does not show, and how it would scale. Every
   question cites a link to the code or commit. Removed credit is read as in step 3. E-mail
   addresses, commit trailers (`Co-authored-by:`) and git author names are taken out of every text.
   No model is used.

The list is for a person to read: the program contacts no one and keeps no contact details.

## Services and what their terms allow

Only the GitHub REST API (and `git clone` of public repositories). Read on 2026-12-13:

- **Acceptable Use Policies, section 7**: collecting information "through our API" is not scraping.
  Information from GitHub may not be used "for spamming purposes, including for the purposes of
  sending unsolicited emails to users or selling personal information, such as to recruiters,
  headhunters, and job boards". **Section 8**: personal information may only be used for the purpose
  the user authorised, and "do not contact" requests must be honoured.
- **Terms of Service, section H (API Terms)**: excessive or abusive requests can get API access
  suspended; tokens may not be shared to get past the rate limits; the API may not be used to
  download data for spamming or for selling users' personal information.
- **Rate limits**: 60 requests an hour without a token, 5,000 with one; search 10 a minute without a
  token, 30 with one; at most 1,000 results per search. On a secondary limit, wait at least a minute
  before retrying, and stop when told to.

What the scout does about each:

- No e-mail address, real name or other contact detail is stored or shown. The API replies are cut
  to repository fields and commit ids before they are cached (tested: a reply with a name and an
  e-mail leaves neither in the cache). The clones, which hold commit e-mails, live in a temporary
  folder deleted after each account.
- Nothing is sent to anyone, sold or published; the output is a local list for one hiring decision,
  with public profile and code links only. Contact is a person's decision, through whatever channel
  the developer published for it.
- `--exclude FILE` lists logins that asked not to be listed; they are dropped before anything about
  them is read.
- Requests are paced (search every 10 s without a token, 3 s with one), the client stops with 2
  requests of the hour left, waits once on a secondary limit (the retry-after time, else 65 s) and
  then stops. `GITHUB_TOKEN` raises the limits and is never written anywhere. A run takes 20 to 40
  requests.
- Everything read is cached, so a rerun sends no request for it.

The open point is the recruiter sentence in section 7: a short list for a hiring manager is a use the
policy names next to spam. The design keeps to the narrow reading (no personal data, no outreach, no
resale), but whether that is enough is a judgment for whoever runs it, not something the code can
settle.

## Results

### The JD check

| JD | result |
| --- | --- |
| the 6 sample JDs, the ranking JD, the 6 own-candidate JDs | accepted, 2 to 4 must-haves and 2 nice-to-haves each; own_03's "Text processing" is the only requirement left as not checkable |
| `scout/examples/vague_jd.md` (a "rockstar developer" ad) | refused: 0 of 1 requirements checkable, no must-have, and the traits it asks for are named (attitude, can-do, communicate, dynamic, love to code, passionate, rockstar, self-starter, team player) |
| "Passion for coding / Team player / Python" (test) | refused: only 1 of 3 requirements checkable (Python); 2 ask for traits only |
| "Python / SQL / Excellent communication skills" (test) | accepted; communication kept apart as not checkable |

### Helping with a refused JD

A refusal that only says "too vague" leaves the person who wrote the ad where they started. So a
refused JD now also gets `refusal.md` (and the same on the web page, with a button that puts the
draft in the box). It proposes requirements code can show, each taken from something the ad
already says:

- the requirements it has that code can show are kept, and "Docker is a plus" goes under nice to
  have even when the parser read it as a must-have;
- a language or tool named outside the requirements ("we build our backend in Python with
  PostgreSQL") is moved into them. In running text a tool counts only when written as a name, so
  "we react fast" and "express yourself" do not propose React or Express;
- a trait with a near neighbour in code becomes that: "communicate well" becomes a README and
  commit messages that say why, "detail-oriented" becomes tests. Only these two are used, because
  their links were right when read by hand. "Team player" could have become "Git in a team" and
  "problem solver" a fixed bug, but those links were mostly weak in the check above (commit counts
  in one-person repositories, one-line fixes), so they stay with the interview;
- when no language is named, a `[language]` line asks for one. The program does not guess it, and
  the line names no language itself, so the draft as it is would be refused again (a first version
  wrote "for example Python, Java or TypeScript" there, and the detectors read Python from it);
- "modern technologies", "our tech stack" and the like are pointed out, to be replaced by the list;
- traits nothing in code can show ("passionate", "rockstar") are listed as left to the interview.

The draft is never searched with by itself: a person edits the ad and checks it again. For the
rockstar ad the draft is `[language]` plus documentation, with eight traits left to the interview,
and it is accepted once a language is written in. Tests: every proposed line is read by the
detectors; the rockstar draft is refused as it is and accepted with Python; tools in the
introduction are moved and "react" in a sentence is not.

### Two live runs (2026-12-13, no token)

| JD | searches | accounts checked | verified | must-haves shown by the verified | API requests | time |
| --- | --- | --- | --- | --- | --- | --- |
| candidate 03 (Python, REST APIs, SQL, testing) | 3 | 12 | 5 | 4/4, 4/4, 3/4, 3/4, 3/4 | 29 | about 1.5 min |
| candidate 06 (C++17, data structures, Linux, debugging) | 2 | 16 | 5 | 4/4, 4/4, 4/4, 3/4, 3/4 | 34 | about 1.5 min |

API requests are the cached replies behind each list (the C++ one includes a few from runs made
while tuning). Why the other 18 accounts were not verified (a repository can have more than one reason):

| reason | Python run | C++ run |
| --- | --- | --- |
| 80% or more of the code came in one commit | 5 | 4 |
| no commit linked to the account (made with an e-mail address not on the account) | 0 | 4 |
| a commit removed credit to another author (strong) | 3 | 2 |
| the account wrote less than half of the lines | 1 | 2 |

Rerunning both from the cache (`--offline`) gives the same short list (compared field by field), with
0 API requests.

The results stay in `runs/scout/` (not committed: they name real accounts).

### What the live runs changed

- **The injection and removed-credit flags were too strict here.** The first Python run left out
  2 accounts for "text aimed at automated readers": both were instructions for AI coding tools in
  their own repositories (an `.agents/` skills folder, a config file "annotated for AI agents"), not
  attempts to steer a reviewer. Two more were left out for README sections that were rewritten
  (weak removed-credit signs). The interviews only ask about these, so false alarms cost little
  there; here they drop a person from the list. Now only strong removed credit counts; injection
  hits and weak signs are notes to read before contact.
- **SHA-256 repositories.** One repository used 64-digit commit ids, and the interviews' git reader
  took only the first 40 characters, so it counted 0 lines for everyone. Fixed in
  `interviewer/gitrepo.py` (numstat and blame), with a test in `tests/test_forensics.py`. A hidden
  test repository could have had the same problem.
- **Searching the README** (`in:readme`) hit GitHub's secondary rate limit on the third query
  without a token; the searches now look at name, description and topics only.
- **Too few checked.** With 8 accounts and only the most specific search, the C++ run verified
  nobody: all 8 benchmark repositories were single-commit uploads, unlinked commits or someone
  else's work. Now a language-only search follows the specific ones, and checking goes on until 5
  are verified or 16 are checked.

### Checking the checks (2026-12-18)

The two runs above said "shown" 53 times and left 18 accounts out, but nobody had opened the links
to see whether they were right. `scripts/scout_audit.py dump` clones every repository at the commit
that was read and prints the lines behind each link; every one was read and labelled:

- right: the linked code shows the requirement;
- elsewhere: the repository shows it, but the first link is the wrong file;
- weak: related, but a stretch (a `sqlite3` call for "SQL", a solo repository's commits for "Git in
  a team");
- wrong: the code does not show it.

Each reason for leaving an account out was checked against the git history the same way (right,
wrong, or unknown when the history cannot settle it). `scripts/scout_audit.py score` counts the
labels. The labels are in `runs/scout_audit/` with the runs (not committed: they name accounts).

What the reading found:

| problem | example |
| --- | --- |
| every "removed credit" was false | a README restructure, the account's own MIT licence, "based on API version" in a changelog, an order "book" |
| own share too low | 73% of one repository was `github-actions[bot]` updating a data file; 55% of another was the account's own no-reply address |
| not linked | the git name was the login itself, with a private e-mail address |
| links to files that show nothing | `package-lock.json` for debugging, `.github/workflows/ci.yml` and `index.html` for Python, a vendored library for C++ |
| labels dropped | the scout passed the requirement without its label ("Storage basics: ..."), so a side remark counted as the skill, unlike in the interviews |
| a rerun could not repeat a run | one account rewrote its history after the first run; the pinned commit was gone and the rerun said only "git reset failed" |

The fixes are the rules in step 3 (credit lines, no-reply address and login name, bots, vendored and
tool files, language links), the label passed on, and a plain reason when the commit read before is
gone. Thresholds did not change. Then both runs were made again from the cache with `--all`, so
the same 28 accounts were checked, and every new link was labelled the same way:

| shown, must-have | right | elsewhere | weak | wrong |
| --- | --- | --- | --- | --- |
| before (10 verified) | 24 of 35 (69%) | 4 | 2 | 5 (14%) |
| after (15 verified) | 39 of 48 (81%) | 2 | 4 | 3 (6%) |

| shown, nice-to-have | right | elsewhere | weak | wrong |
| --- | --- | --- | --- | --- |
| before | 3 of 18 | 1 | 4 | 10 |
| after | 9 of 19 | 0 | 6 | 4 |

| reason left out | before: right / wrong / unknown | after |
| --- | --- | --- |
| 80% or more in one commit | 9 / 0 / 0 | 9 / 0 / 0 |
| removed credit | 0 / 4 / 0 | none given |
| the account wrote too little | 1 / 2 / 0 | 1 / 0 / 0 |
| no commit linked | 0 / 1 / 3 | 0 / 0 / 3 |
| history rewritten since the first run | (not a reason before) | 1 / 0 / 0 |

Six accounts that were wrongly left out are now verified; one is no longer verified because its
history was rewritten and the rerun cannot read what the first run read.

**A fresh JD.** The fixes came from reading these two runs, so they could just fit them. To test
that, a third live run was made after all the fixes, on a JD the rules were never tuned on
(candidate 02: Java, object-oriented programming, REST basics, testing; nice to have Git in a team
and SQL), with `--all`, no token: 16 accounts, 9 verified, 22 API requests, 2.4 minutes. The same
labelling:

| | right | elsewhere | weak | wrong |
| --- | --- | --- | --- | --- |
| shown, must-have (30) | 23 | 0 | 7 | 0 |
| shown, nice-to-have (16) | 7 | 0 | 9 | 0 |

The weak ones are the detectors' meaning, not the scout's: "Git in a team" is shown by the number
of commits even in a one-person repository, and "object-oriented programming" by a count of classes,
once linked to a Rust file. Of the 7 accounts left out, 4 had most of the code in one commit (all
right). Of 3 removed-credit reasons, one was right (a README that said the code was "examples to
support my course" by another author lost that line), one was wrong (a vendor's NOTICE file removed
together with the driver it came with), and one is unknown (a licence changed from "MiniCloud Team"
to the account owner's name). One account wrote 13% of its lines as counted, but its other git name
looks like the same person: unknown.

### Interview plans

The three runs above, made again from the cache, give 24 plans for the 24 verified accounts, 145
questions (4 to 7 each, 6 on average). Every question except "how would you add X" cites a link to
the code or a commit. By kind: what the project does 24, the hard part of an own commit 24, a job
requirement the code shows 23, scaling 19, why the approach changed 15, how a bug was found 13, a
requirement the code does not show 8, the account's part of a team repository 6, a bulk commit 5,
how the main code works 5, a licence holder 3.

Two things the plans showed: the first plans asked "an earlier README credited Binance SBE" (an
order-book README rewrite that the check had already set aside) and "the LICENSE names license to
reproduce, prepare Derivative Works of as the copyright holder" (a line of the Apache licence read as
a name). So the plan now reads credit as step 3 does, and leaves out licence holders in vendored
code or made of licence wording. Making the plans adds about 1.4 s per verified account (86.8 s
against 77.3 s for the C++ run from the cache).

The short lists are the same with and without the plans: `shortlist.json` of all three reruns is
equal, field by field, to the run before the plans were added. Nothing in `interviewer/` changed.

## Known limits

- GitHub only, and only people whose work is public. Most students' best work is not, so absence
  from the list says nothing about a person.
- "Verified" means the account wrote that code and the detectors find the skill in it. It does not
  mean the code is good or that the person wrote it without help; that is what the interview is for.
- The search favours what repository names and descriptions say. A strong project with a poor
  description is missed.
- Search results change from day to day; the cache makes one run repeatable, not two runs on
  different days.
- Commits made with an e-mail address that is not on the account, and a git name that is not the
  login, cannot be linked to it, so such an account is not verified even when the code is theirs.
- What a requirement means comes from the interviews' detectors, which the scout shares on purpose.
  Some are loose for searching strangers: "data structures" was shown by an array push in
  JavaScript, "storage basics" by writing a file, "Git in a team" by commits in a solo repository.
  Changing them would change the interviews' results, so they were left as they are.
- Vendored code is left out of the links, but not out of the share of lines or the language
  percentage.
- The checks were read and labelled by one reader. The labels are in `runs/scout_audit/`, so
  someone else can disagree with them line by line.
