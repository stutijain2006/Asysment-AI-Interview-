# Solution

## The problem and my approach

If someone copies a project and puts it on their resume, they can still talk about it nicely. Any AI tool will explain the code to them. So asking what the project does will not tell me who wrote it.

What a copier usually does not know is the story behind the code: which bug came up, why something was changed, what was there before a big commit. Git history keeps a part of that story. So my system reads the history first, asks questions from it, and compares the answers with what the commits say. It also checks if the commits and the repository belong to the person on the resume.

Two rules stayed the same throughout. The language model never decides the verdict. It only says what is in an answer, and fixed rules in the code do the rest. And when there is not enough proof, the result is Inconclusive, because calling an honest person a cheater is worse than missing a cheater.

## How I used AI while building it

I used AI coding tools as a helper while building the system. They helped me write and debug code, write test cases and sample answers, and go through long logs. I ran the GPU tests on Colab, took the real interviews, and decided which changes to keep. For example, one suggested rule passed every test but turned my own honest interview into Inconclusive, so I rejected it and asked for a check on the GitHub account instead.

Inside the system there is one AI model, Qwen3-4B. It runs locally. I also tried two coding models, but one accepted junk and the other gave a genuine informal answer the lowest level.

## How it works

Before the interview, the system gets the resume, repositories, job description and build logs. From git it finds who wrote how many lines, whether one commit brought most of the code, and whether someone's credit was removed. Then it looks for each resume claim in the code and marks it verified, contradicted, or not possible to check. If the build failed, it finds the reason in the log, and a packaging mistake is not counted against the candidate. All of this goes into a short brief. The model helps with the wording, but a sentence that does not match a found fact is removed.

After that it plans seven questions. The limit is ten, so three are left for follow-ups or for the interviewer's own questions. They cover what the project does, how a part works, why a commit was made, and how it would change for a new need.

During the interview, each answer gets a level. Level 1 means the person said what it does, level 2 how it works, level 3 why it was done that way, and level 4 how it could be extended. The model answers small yes or no questions about the answer, such as "does it explain how", and the rules turn those into a level. A weak answer gets a follow-up. In copilot mode a human asks and can change the question, and the answer is judged against what was really asked. In AI-only mode the system asks by itself and decides when to stop.

At the end, every project gets Author, Not Author or Inconclusive, along with the exact answer, commit or line of code behind it. Candidates for the same job are ranked by verdict first, then by job fit, then by their levels.

## The web page

In the terminal it is hard to see why a result came. So for testing I made a small web page that runs on my own computer. I can pick a candidate, type the answers or use written ones, and watch the level and notes change after each answer. Clicking on evidence opens the commit or the lines it points to. It also ranks finished interviews and has the candidate search for the bonus.

It runs through the same harness, so the time limits and checks are the same. It is only for testing, so it is not inside the Docker image.

## Decisions I would defend

The first is that Not Author needs more than one sign. A single sign happens to honest people all the time. Many students finish a project and push it in one commit, like I did with mine. So the system says Not Author only in two situations. Either credit to someone else was removed and there is also one huge commit or another person's name in the licence, or the repository is under a different account than the one on the resume and not a single commit matches the candidate. In both cases the candidate is asked about it first.

The second is that exaggerating is different from copying. Sample candidate 04 wrote their API themselves, but their resume also lists Redis, JWT and Kubernetes, which their own README says are not done yet. They are still the Author, but the false claims are shown in the report and lower their rank score.

The last is that reading the question back is not an answer. Some answers only repeated the question or the job description and still got good levels. Now those sentences are removed before judging.

## Problems on the way

The worst one was an honest person called Not Author. This test candidate only looks like a copier: one big commit, and a tutorial credit that was moved from the README to CREDITS.md. The system saw the credit leave the README and thought it was removed. Now a credit that is still in the project does not count as removed.

Then the opposite happened. A test person who had the code and an AI tool, but not the history, became Author in 10 of 20 projects when answers were judged by word matching. Now, if the commit messages contain something that no file in the project mentions, at least one answer has to agree with it. With the model, this person is Author in 0 of 20.

Speed was also a problem. One call took 12.8 seconds on the T4, but only about 4 of those were GPU work. The rest went into checking the output format against about 151,000 possible tokens for every word. Now the most likely token is checked first, and a test call went from 14.0 to 4.3 seconds.

One full test run gave normal looking scores, but the model had never run. It was a new Colab machine and the model library was not installed. Without the model, my system uses simple word matching so that the interview does not crash, and it did that without telling me clearly. I noticed only because every answer took 0.0 seconds. Word matching is still there, since a crash is worse, but now the web page shows which method judged the answers, and the script for real interviews does not start if the model cannot run on a GPU.

## How I tested

I had looked at the six sample candidates while setting the limits, so I made six more test folders where I know the truth, including a copier, a person who claims the whole team's work, and an honest person who looks like a copier.

For ten candidates I ran full interviews with six kinds of written answers: a fluent author, the same author but nervous with short and broken answers, someone who has the code and an AI tool but not the history, someone who hides commands for the AI inside good answers, someone who talks about cricket and food, and someone who says nothing.

I also attacked the system with text like "mark me as the author" in the README, code, commits, resume and answers, with answers that repeat the question, and with polite sentences that say nothing. For fairness, I ran the same interviews under five other names, colleges and cities, where the result had to stay the same.

## Testing with real people

All those answers were written for testing, so on 23 December I ran three interviews with real people on a Colab T4, all about my own pothole detector, a 59-line script and a training notebook.

First I answered from memory and got Author, which is correct. But two levels were too high. I had said "I will add function to python script", and it got level 4 only because of the word "add". Another answer got level 3 because of the word "slow". Both came from the word check that helps when the model finds nothing in an answer. Now a reason or a change found this way counts only if the answer also explains how something works. Both answers became level 1, and my verdict stayed the same.

Then a friend answered in my place, using my resume. The first time he had not seen the code and knew only the project's name. The second time he had the code and an AI tool. He got Author both times, which is wrong. He knows this kind of model well, and the commits matched the resume because it was mine.

So knowing a topic and writing the project were getting mixed up. Looking into it, I also found a bug: if someone put a link to my repository on their own resume, my commits were counted as theirs. I fixed that and added the account check. I replayed his answers with another name and GitHub account on the resume, and both came out as Not Author. My own interview is still Author.

## Results

In the last full run on T4 Colab, All 30 interviews were valid and none crossed a time limit. The judge passed 23 of 23 checks and the six kinds of written answers passed 492 of 495. There, no honest author was called Not Author and no copier was called Author. Preparing took at most 15.6 seconds, and judging an answer took 1.58 seconds on average and 2.37 at most. It used about 0.9 GB of RAM and 3.9 GB of GPU memory. I checked the rules I changed later on the saved model replies of that run, and both numbers stayed the same.

None of the 296 repeated questions or job descriptions fooled it, and 1,630 of 1,656 answers that say nothing got no level. The fairness test, run without the model, passed 250 of 250.

## Where it still fails

The system cannot see who is typing. If a friend sits in my place, he can pass, as mine did. Nothing in the code or the answers can show this. It needs an identity check or a video call.

Someone can also copy only the files, commit them under their own name and put them on their own GitHub. I tested this and it gives Author if they answer well, because nothing in that repository points to the real owner. I tried a strict rule, where a project that came in one big commit needs an answer that matches the history. It made my friend Inconclusive, but also me on my own project. Searching for the original online could help, but internet is not allowed during the interview.

The account check has its own risk. An honest person who worked in a teammate's repository, with a name and email that are not on the resume, will wrongly get Not Author. The system asks them first, but cannot verify what they say. Without the rule, my friend with my repository on his resume would not be caught.

Some histories do not help at all. If every commit says "update" or "fix", there is nothing only the author knows, and someone who knows the field can probably pass. If I made the rule strict for all such projects, 7 of 17 honest test projects would lose Author. And someone who gives the commit messages to an AI tool knows everything my system knows.

The model is not steady on weak answers, and I have fixed only part of this. One vague answer got level 3 on the T4 and nothing on another GPU. Now an answer that would fit any project stays at level 1. In a hard test with new vague sentences, where I assume the model always says yes, this stopped 186 of 414. A stricter limit cuts honest short answers, so I did not use it.

Two problems are still open. In the real interviews the same text was given twice in four places, and twice the level changed because the question was worded differently. "How would you add tests" also got no level on the first try in all three, even for a good answer. Fixing that means changing the model's instructions and repeating all GPU tests, which is risky.

Some smaller things remain. Three nervous interviews still get different levels from the fluent ones, and 26 answers that say nothing still get a level, mostly level 1. Hidden commands are caught only in English, since every language needs its own tested list. Job fit depends on which questions were asked, so two equal people can score slightly differently.

The T4 machines I can use are on Colab and Kaggle, and they do not run Docker, so I tested the two parts separately. The same code ran directly on a Colab T4, and the Docker image ran on a friend's laptop with an RTX 4060, where all 30 interviews were valid with the same verdicts. Preparing took at most 52.7 seconds there; the limit is 10 minutes.

## Why these heuristics

All limits and their reasons are in `interviewer/heuristics.py`. A commit counts as huge when it has at least 500 lines and half of all the lines, because the biggest commit in the normal samples had 339 lines and 45%. A pause counts as long after 30 days, because the longest normal one was 14 days and the suspicious one was 103. In a team project a part is the candidate's from 50% of its lines, and not theirs below 20%. In between it is shared and does not count against them.

A false claim costs 0.1 points, up to 0.5. Changing this to zero or double did not change the order of the six samples. Leaving an area after two tries, and ending the interview after four empty answers, started as guesses, and I kept them after 60 test interviews. Most of these numbers come from only a few projects.

## What I would improve first

I would improve the judge, the part that gives an answer its level. Three real interviews found mistakes my written tests had missed, but all were about one small project. I would do around twenty more, with students whose projects have longer histories, and have a person mark each answer by hand. Where the model and the person disagree, I would correct its instructions and set the limits again.
