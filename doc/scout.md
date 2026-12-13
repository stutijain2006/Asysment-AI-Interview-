# Candidate search: the bonus (day 19)

A separate program, the only part of the project that uses the internet. It never runs during the
interviews and the interviews never import it.

```
python3 -m scout --jd JOB.md --out runs/scout/NAME [--offline] [--exclude LOGINS.txt] [--today YYYY-MM-DD]
```

Code: `scout/jdcheck.py` (vague or not, requirements), `scout/search.py` (GitHub searches),
`scout/github.py` (API client), `scout/verify.py` (checks each account), `scout/__main__.py` (the
run), all thresholds with their reasons in `scout/rules.py` (`RULES`, also written to
`requirements.json`). Tests: `tests/test_scout.py` (14, no network: GitHub is a fake and the
repositories are the sample bundles).

Output in the `--out` folder: `requirements.json` (the JD check), `shortlist.json` and `shortlist.md`
(best first, with reasons and links), `cache/` (what was read from the API, and the commit each
repository was read at). Exit code 3 when the JD is refused, 2 when GitHub stopped the run before
any account was checked.

## Pipeline

1. **Vague or not.** The interviews' JD parser (`interviewer/jd.py`) reads the requirements and
   whether each is a must-have or a nice-to-have. A requirement is **concrete** when the interviews'
   own detectors can look for it in code (`relevance.probes_for`: a language, a tool of `TECH`, or a
   skill of `CONCEPTS` such as testing, SQL, an HTTP API, debugging). The rest is kept apart as "not
   checkable in code, left to the interview", and trait words ("passionate", "team player",
   "rockstar") are named. The JD is **refused** when fewer than 2 requirements are concrete or no
   must-have is: the search could not tell candidates apart. The reply gives every reason.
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
   addresses. A repository counts for the account only when:
   - the account wrote at least 50% of all lines ever added,
   - no single commit of the account brought 80% or more of them (code that arrived in one piece
     shows nothing about who wrote it, as with a bulk commit in the interviews),
   - no commit removed credit to another author (strong signs only, as in the report rules).

   Then each concrete requirement is shown, partly shown or missing by the same detectors as in the
   interviews, with links to the file and lines at the commit that was read. An account is
   **verified** when at least one repository counts and its code shows at least one must-have.
   Checking stops at 5 verified accounts or 16 checked.
4. **Short list.** Verified first, then more must-haves shown, more nice-to-haves, found by more
   searches, then the login. Every entry has its reasons: what was found where, or why the account
   is not verified. Text addressed to automated readers is a note for the reader of the list (see
   below), never a reason by itself.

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

## Known limits

- GitHub only, and only people whose work is public. Most students' best work is not, so absence
  from the list says nothing about a person.
- "Verified" means the account wrote that code and the detectors find the skill in it. It does not
  mean the code is good or that the person wrote it without help; that is what the interview is for.
- The search favours what repository names and descriptions say. A strong project with a poor
  description is missed.
- Search results change from day to day; the cache makes one run repeatable, not two runs on
  different days.
- Commits made with an e-mail address that is not on the account cannot be linked to it, so such an
  account is not verified even when the code is theirs.
- The language evidence of "a complete program" cites the first code files by name, which can be a
  script in `.github/` rather than the main code.
