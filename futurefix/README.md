# Future fixes

Known problems of the SparkLens prototype that are **not fixed yet**, with a proposed fix for
each. One folder per category, one file per problem.

## Categories

| Category | Folder | What goes there |
|---|---|---|
| Learning and corrections | [`learning/`](learning/) | how the system learns from users: personal and shared corrections, shop memory, ML retraining |

## Problems

| # | Problem | Category | Status |
|---|---|---|---|
| 01 | [Crowd vote ties](learning/01-crowd-vote-ties.md): on a tie the first majority wins, and one user can vote many times | Learning and corrections | not implemented |

## Adding a problem

1. Pick the category folder, or create a new one and add it to the Categories table.
2. Add a file named `NN-short-name.md`, with the next free number (numbers are global, not per
   category).
3. Inside: how it works today, the problem with an example, the proposed fix, tests to add.
4. Add a row to the Problems table.
