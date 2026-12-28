# Research

## What I was trying to find out

A candidate puts a project on their resume and gives me the repository. How do I find out whether they really built it?

To answer that, I looked at how projects are checked today, what the AI interviewers on the market do, and which methods could help me read code, pick questions and judge answers. Links are at the end.

## How projects are evaluated today

Most interviewers start with the resume. Some open the GitHub link and read the README. This is quick, but the README is the candidate's own description, and a tidy repository can be somebody else's work. The commit history would tell them more, but it takes time to read.

Then comes the conversation: "tell me about your project", "what does this function do", "what was the hardest part". A good interviewer can go deep here, but it depends on the person and how well they prepared. Many of these questions can also be answered from the final code alone. Someone who copied a project can paste it into a chatbot the evening before and learn the answers.

Many companies also give a coding test or a take-home task. Everyone gets the same one, so candidates are easy to compare. It shows how someone solves that task, not whether they wrote the project on their resume.

The last way is a structured interview, where every candidate gets planned questions and is scored on the same scale. Hiring research supports this. Sackett and colleagues (2022) found that structured interviews had the highest average link with job performance (about 0.42), ahead of job knowledge tests (0.40), work samples (0.33) and cognitive ability (0.31). Their results also vary a lot, so structure helps but does not guarantee a good interview.

So I decided to plan the questions, use one scale for everybody, and read the history before the interview starts.

## AI interviewers and tools that exist

| Tool | How it works | What I was missing |
| --- | --- | --- |
| HackerRank Chakra | Voice interview planned from the job description. Scores point to a moment in the transcript | The repository used in it comes from the employer |
| CodeSignal AI Interviewer | About 15 minutes, on skills the company picks. Asks again if an answer is thin | It is about skills, not past projects |
| Karat | Trained human interviewers with AI support | Needs a person every time |
| HireVue | Video interviews at a very large scale, now with coding | Nothing I found on project ownership |
| PracterViews | Hackathon project that asks about your GitHub repositories | No mention of git history, scoring or who wrote the code |

PracterViews is the nearest to my idea, because its questions come from the person's own project. Two things in the others are worth copying: Chakra can mark a requirement "Not assessed" instead of guessing, and CodeSignal leaves the final decision to people.

A comparison by HackerEarth says that telling real understanding apart from AI-written code is "not fully solved", and that integrity features reduce the risk but do not remove it. I agree, and I tried to be equally careful about my own system.

## The gap

These tools are good at follow-ups and at scoring everyone the same way. But what they judge is mostly what the candidate says or does during the session. In the pages I went through, nobody compared the answers with the commit history of the candidate's own project.

That history has things the final code usually does not: what was tried and removed, how a bug was noticed, what was there before a big change. The author lived through all of it. A person who only has the final code did not. This became the main idea of my system.

## Methods for understanding code

The first idea was the obvious one: give the whole repository to a language model and ask it what is going on. I rejected it. I could only use a local model on a 16 GB GPU, and some repositories are too long for that. A model can also describe code that is not there. If I am going to question someone's honesty, I need to point to the exact line or commit, so I wanted facts first and the model later.

The facts come from git. Every commit records who changed what and when, so the history reads like a diary of the project. There is also a command called git blame. It goes through a file and shows, for each line, who last changed it. Neither of these needs a model, and they give the same result every time. The weak point is that names and dates in git can be set by hand. So I treat them as hints, not proof.

Next I had to work out who built a particular feature in a team project. My first attempt was to find the files related to the feature and count how many lines each person wrote in them. It went wrong on one of the sample teams. The resume claimed the order system, and the count gave it to the candidate. She had actually written the notifications, but that code mentions every order status, so it looked like order code. I then ran git blame only on the lines that match the claim. That was better, but it still could not settle this case. What settled it was a commit message: the commit that added the order statuses was a teammate's.

I also needed to break the code into proper pieces. For this I used Tree-sitter, a tool that reads code the way a compiler does. It knows where each function and class starts and ends, and it works for many languages. So a question can be about one exact function with its line numbers, and not a random block of text.

To find the right piece for a question or a job requirement, I used BM25. It is an old search method that works on words: a piece of code scores higher if it has the words I am looking for, and rare words count more than common ones. The other option was embeddings, which turn text into numbers so that similar meanings land close together. They would connect "login" with "authentication", and BM25 does not. But they need a second model in memory, and with BM25 I can see exactly which words brought up a result. I preferred that.

I also looked at plagiarism checkers. A checker compares a project with a collection of other projects. I had no such collection, and the system has no internet while it runs, so I left it out. A company that has one could add it.

## Methods for choosing questions

For this part I started from something closer to home. I sat in the intern season at my college, so I know the candidate's side of the table better than the interviewer's.

Anyone who has been through it knows the usual list: explain your project, what was your role, why this database, what was the biggest challenge. Everybody prepares for these, and there is nothing wrong with that. The trouble is that a prepared answer sounds the same whether you built the project or only read about it the night before. Group projects make it harder. The same project can be on four resumes, and each one can say "built", even if one person did most of the work.

What is hard to prepare is the messy part. If you spent two nights on a bug, you remember what you saw on the screen and what you wrongly blamed first. If you removed something you had added a week earlier, you know why. None of this is in the README, and nobody thinks of learning it from someone else's project.

So I went looking for the messy part in the commits. If a commit fixes a bug, I ask how they noticed it and what caused it. If something was added and then reverted, I ask what went wrong. If the approach changed, I ask what was wrong with the old one. If a whole project arrived in one commit, I ask what it looked like before that. There can be an honest reason, since many students only learn git properly halfway through a project, so it is a question and not an accusation. In a team project I ask about the candidate's own commits, because it is unfair to test someone on a teammate's code.

Being nervous in the first few minutes is normal, so the interview opens with an easy question about what the project does, and the harder ones come later. I plan about seven questions and not ten, because a good follow-up needs room.

Teachers have the same problem with homework, and I borrowed from them. Lehtinen and colleagues (2021) suggest asking students about their own programs even after the tests pass, because working code does not prove understanding. Obermüller and Fraser (2025) do it with fixed question types filled in from each student's project, which is how mine work too. Their questions are about the finished code. Mine are mostly about how it got there.

I also thought about letting the model write the questions freely. They would sound more natural. But a small model can ask about something that does not exist in the project, and imagine being asked that in a real interview. So my questions are templates filled with checked facts. They sound a bit plain, and I accepted that.

## Methods for judging answers

The simplest way is to show the model an answer and ask for a mark. Zheng and colleagues (2023) found that a strong model agreed with people more than 80% of the time. They also found some bad habits. The order in which answers are shown changes the result, longer answers get better marks, and models tend to prefer their own style. The one about length worried me most, because a nervous person often gives a short answer that is still correct.

A better way is to give the model a rubric, meaning a written list of what to look for. Deng and colleagues (2025) tested this on short answers. The model agreed well with experts when it only had to choose between two options, and less well when the scale had more steps. That is why my model never gives a mark. It only gets small yes or no questions, like "did the answer say this point?" and "does it explain why?". Fixed rules then turn those into a level from 1 to 4. Roughly, 1 means the person can say what something does, 2 how it works, 3 why it was done that way, and 4 how they would change or extend it.

I could also skip the model and only check whether the right words appear in the answer. This is fast and predictable, but it fails when someone says the same thing in different words. I kept it as a backup for when there is no GPU, and as a second check in a few places.

Two methods I rejected completely. One is judging how confident the person sounds. Confidence is not evidence, and this would punish people who are nervous or not fluent in English. The other is AI text detectors. They look at the writing style, which says nothing about who built the project, and one wrong result would accuse an honest person.

For the model itself, I tried three that run locally, all on the same answer: a genuine one, but written informally. Qwen2.5-Coder-3B scored it too high and filled in key points that meant nothing. Qwen2.5-Coder-7B scored it too low, which is the worse mistake, because the author was real. Qwen3-4B gave the level I expected, so I chose it. One answer is not a real evaluation, so I tested it on many more later. That is in SOLUTION.md.

## Attacks

A candidate can also write to the machine instead of to the interviewer. Zhang and colleagues (2026) looked at about 200,000 real resumes and found hidden text meant for AI in about 1% of them. More than 90% of these did not contain a direct instruction, so searching for "ignore previous instructions" is not enough.

My system uses patterns only to find and report such text. The real protection is that text from a candidate is never treated as an instruction, and that the model has no power to give a verdict.

## Bonus: searching for candidates

I used only GitHub: its public REST API, and cloning of public repositories. No LinkedIn and no job sites.

Before writing it I went through GitHub's Acceptable Use Policies, Terms of Service and API limits. Collecting information through the API is not counted as scraping. But it may not be used for spam, unsolicited emails or selling personal information, "such as to recruiters, headhunters, and job boards", and personal information may be used only for the purpose the user allowed. The limit is 60 requests an hour without a token and 5,000 with one, and tokens may not be shared to get around it.

So the search stores no email addresses or real names, contacts nobody, slows itself down, and deletes each cloned repository after reading it. People who asked not to be listed can be excluded. One point stays open. The policy names recruiters next to spam. I read it as forbidding the sale of personal data and mass emails, but a company should check this for itself before using the search.

To be marked "verified", an account must have written at least half of the lines, with no single commit bringing 80% or more of the code and no credit to another author removed. The code must also show at least one must-have of the job. This only means that the account wrote code which shows the skill. It does not say that the person is good or wrote it without help. That is what the interview is for.

## Sources

The section on choosing questions also comes from my own intern season.

- Sackett et al. (2022), as described by SIOP: https://www.siop.org/tip-article/is-cognitive-ability-the-best-predictor-of-job-performance
- HackerRank Chakra: https://www.hackerrank.com/blog/how-do-ai-interviewers-work/ and https://www.hackerrank.com/blog/how-chakra-scores-an-interview/
- TechCrunch on Chakra: https://techcrunch.com/2026/10/05/hackerranks-ai-interviewer-offers-a-glimpse-into-what-job-interviews-could-become/
- CodeSignal: https://codesignal.com/ai-interviewer
- CodeSignal on HireVue: https://codesignal.com/blog/hirevue-alternatives/
- HackerEarth comparison (Karat, HireVue and others): https://www.hackerearth.com/blog/ai-interviewers-for-software-engineer
- PracterViews: https://devfolio.co/projects/practerviews-b055
- Lehtinen, Santos, Sorva (2021): https://arxiv.org/abs/2103.11138
- Obermüller, Fraser (2025): https://arxiv.org/abs/2510.11658
- Zheng et al. (2023): https://arxiv.org/abs/2306.05685
- Deng et al. (2025): https://arxiv.org/abs/2601.08843
- Zhang et al. (2026): https://arxiv.org/abs/2605.28999
- GitHub policies: https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies and https://docs.github.com/en/site-policy/github-terms/github-terms-of-service
- GitHub API limits: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api
