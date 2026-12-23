# Interviews with real people (2026-12-23)

Every answer before this was written by the side that built the system. These three were typed by real people, with
`scripts/real_interview.py` on a Colab T4 (model judge, AI-only mode, no limit missed). All three are about the same
repository: a pothole detector, one 59-line script and a notebook, 5 commits on one day, 95% of the lines in one commit.

| who answered | verdict | levels (ownership, understanding, design) |
| --- | --- | --- |
| the author, from memory | Author, right | -, 2, 3 (3 came from the word check, fixed since: doc/judge.md) |
| a friend who knows such models, told only the project's name | **Author, wrong** | 2, 1, 1 |
| the same friend with the code and an AI tool | **Author, wrong** | 2, 2, 4 |

The second friend interview came after the first, so the questions were known.

## Why the friend passed

The friend answered in the author's place: the resume and the commits were the author's, so the check of who made the commits passed. After
that, one confirmed answer at level 2 is enough for Author when the history has nothing else to compare with. The levels are not
wrong, the friend knows how such a detector works. The system cannot see who is typing.

## With the friend's own identity

The friend's answers, played again (same replies of the model) with another person's name and account on the resume and the same repository:

| repository given | guessing, before / now | code and AI tool, before / now |
| --- | --- | --- |
| the author's, linked on the resume | Inconclusive / **Not Author** | **Author** / **Not Author** |
| the author's, no link on the resume | Inconclusive / **Not Author** | Inconclusive / **Not Author** |
| a copy under the friend's own account, old commits kept | Inconclusive / Inconclusive | Inconclusive / Inconclusive |

- Before, the owner of a project link counted as one of the candidate's user names, so a link to someone else's repository made their commits the
  candidate's. Fixed (doc/claims.md, "The candidate in git").
- New rule for Not Author: the repository is under another account than the one on the resume, and no commit in it is the candidate's
  (doc/report.md, rule 2). The candidate is asked who wrote the code first.
- A copy with the old commits stays Inconclusive: that is also what an honest person with a second name or email in git looks like.
- A copy of only the files, committed new under the friend's name, is Author with good answers (tried with the same answers). Nothing in such a
  repository shows where the code came from, unless a credit was removed or a licence names someone else.
- What the rule can get wrong: an honest person whose work is in a team mate's or a club's repository and who committed only under a name and email that are not on
  the resume. They are asked, but the system cannot check the answer.
- The author's own interview is Author as before. With the author's resume the friend is still Author: that is someone else sitting the interview.

## Tried and not used

Inconclusive for every project with most of its code in one commit, unless an answer agrees with something only the history records. No
check changed, but the real author became Inconclusive as well, so the rule was dropped.

## Seen and not changed

- The same text given twice, to a question and to its follow-up, got another level in 2 of 4 cases (1 then 2, none then 2). The wording
  of the question moves the model.
- "How would you add tests?" got no level on the first try in all three interviews, also for a good concrete answer (move the save decision into a function,
  check that two equal images are skipped). This costs job fit, not the verdict.
- Three interviews about one small project are a first look, not a measurement.
