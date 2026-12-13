# Future fix: shared corrections (crowd votes)

Status: **not implemented**. This note describes a known limit of the simulation cascade
(`spark_prototype/spark/categorizer.py`, method `correct()`) and a simple way to fix it later.

## How it works today

When a user corrects the category of a shop, the correction:

1. becomes a personal rule for that user (level 1 of the cascade);
2. adds one vote for that category to the shop.

When one category reaches **3 votes** (`CROWD_VOTES_TO_LEARN` in `spark/config.py`), it
becomes the category of that shop **for every customer** (level 3, shop memory).

## The problem

Example: 3 users correct a shop to category X, then 3 other users correct it to Y.

| Correction | Votes | Category for everyone else |
|---|---|---|
| 3 users → X | X=3 | X |
| 3 users → Y | X=3, Y=3 | **still X** |

- **First come wins.** On a tie the first category stays. Y needs a 4th vote to replace X,
  even if X was wrong.
- **One user can count as a crowd.** Votes are not tied to users: one person who corrects
  3 payments of the same shop, or changes their mind several times, adds 3 votes alone.
- **Old votes never go away.** If a user moves from X to Y, their vote for X still counts.
- **Fixed threshold.** 3 votes weigh the same for a shop with 5 customers or 5,000.

The personal rules are fine: each user always sees their own correction. The problem is only
the category shown to everyone else.

## Proposed fix: the category with the highest share wins

Keep it simple:

1. **One vote per user.** Store the latest choice of each user for each shop. If a user
   changes their mind, their old vote is replaced, not added.
2. **The category with the highest share of votes wins**, if:
   - it has at least 3 votes (minimum crowd, as today), and
   - it has at least 60% of all the votes for that shop (a clear majority).
3. **No clear majority, no shared rule.** On a tie or a split (for example 3 against 3, 50%),
   the shared rule is removed and the shop goes back to the ML model or the LLM. Users who
   corrected it keep their personal rule.

The same example with the fix:

| Correction | Votes | Share of the top category | Category for everyone else |
|---|---|---|---|
| 3 users → X | X=3 | X 100% | X |
| 1 user → Y | X=3, Y=1 | X 75% | X |
| 2 more users → Y | X=3, Y=3 | 50%, tie | none: back to ML / LLM |
| 2 more users → Y | X=3, Y=5 | Y 62.5% | Y |

### Code sketch

```python
# in Categorizer.__init__
self.user_votes = defaultdict(dict)        # shop key -> {user: category}

def correct(self, user, tx, category):
    key = self.cache_key(tx)
    self.personal[(user, key)] = category
    if tx.kind == "card":
        self.meta.setdefault(key, (merchant_name(tx.description), tx.mcc))

    self.user_votes[key][user] = category              # one vote per user, latest wins
    counts = Counter(self.user_votes[key].values())
    top, n = counts.most_common(1)[0]
    share = n / sum(counts.values())

    if n >= CROWD_VOTES_TO_LEARN and share >= CROWD_MIN_SHARE and key in self.meta:
        self.cache[key] = (top, "corrections")
    elif self.cache.get(key, (None, ""))[1] == "corrections":
        del self.cache[key]                            # no clear majority any more
```

With `CROWD_MIN_SHARE = 0.60` added to `spark/config.py`.

### Tests to add

- 3 votes X → shared rule X.
- 3 X + 3 Y → no shared rule (tie).
- 3 X + 5 Y → shared rule Y.
- the same user correcting 3 times → still 1 vote, no shared rule.
- a user moving from X to Y → X loses one vote.

## Not covered (later, if needed)

- Users who correct in bad faith on purpose (spam): would need weights per user, for
  example based on how often their past corrections agreed with the majority.
- A threshold that grows with the number of customers of the shop.
