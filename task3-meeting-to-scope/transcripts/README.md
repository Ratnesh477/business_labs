# Transcripts

There is no data pack for this task, and the brief's own instruction is to
"role-play at least 3 client meetings with a friend, record them, and use
the transcripts." In this environment there is no friend to role-play with
and no audio pipeline, so these 3 transcripts are self-written, realistic
role-play scripts instead of a real recording -- the same honest stand-in
approach used for Task 2's 50 emails (also self-written, not a found
dataset). They are not pulled from any real company.

They are written so the system can be checked against ground truth:

- `meridian-01-kickoff.txt` -- first meeting with Meridian Fitness
  Directory (a gym-listing directory site). Mixes requests that an existing
  product setting already covers (search tuning, a custom domain, adding a
  payment gateway, member CSV import) with at least one genuinely custom
  build (a gamified "member leaderboard") and one mismatched
  budget/timeline the system should flag rather than silently accept.
- `meridian-02-followup.txt` -- a second meeting with the **same** client
  that changes the first: drops the native mobile app idea entirely, adds a
  new ask (per-listing email forwarding), shrinks the leaderboard idea down
  to something smaller, and raises the budget/timeline. This is the
  "follow-up that changes the first" the brief requires, and it is what
  `scope-diff/diff.py` is tested against.
- `northpeak-01-kickoff.txt` -- an independent first meeting with a
  **different** client (an attorney-listing directory), used to check the
  pipeline isn't overfit to the Meridian script.

Several requests in these transcripts are deliberately written to map onto
real Brilliant Directories Solution Center articles already ingested into
Task 1's Knowledge Brain (seeded in `task1-knowledge-brain/data/raw/
seed_articles.json`), so the Feasibility Agent's calls into Task 1's API in
`evaluation/eval_cases.json` can be checked against real, known-correct
answers instead of guessed ones.
