"""Shared configuration: categories, MCC tables, thresholds."""

CATEGORIES = [
    "Groceries",
    "Restaurants and bars",
    "Leisure and going out",
    "Transport",
    "Shopping",
    "Subscriptions",
    "Home and bills",
    "Other",
]

# Categories the user budgets month by month (fixed costs are handled separately).
BUDGET_CATEGORIES = [
    "Groceries",
    "Restaurants and bars",
    "Leisure and going out",
    "Transport",
    "Shopping",
    "Other",
]

# MCC codes that identify the category on their own (level "MCC").
MCC_UNAMBIGUOUS = {
    "5411": "Groceries",   # supermarkets
    "5422": "Groceries",   # butchers
    "5462": "Groceries",   # bakeries
    "5812": "Restaurants and bars",   # restaurants
    "5814": "Restaurants and bars",   # fast food
    "4111": "Transport",          # local public transport
    "4112": "Transport",          # rail
    "4121": "Transport",          # taxi
    "5541": "Transport",          # fuel
    "7523": "Transport",          # parking
    "5251": "Shopping",           # hardware
    "5651": "Shopping",           # clothing
    "5661": "Shopping",           # shoes
    "5732": "Shopping",           # electronics
    "5941": "Shopping",           # sporting goods
    "5942": "Shopping",           # books
    "7832": "Leisure and going out",     # cinema
    "7922": "Leisure and going out",     # theatre
    "7933": "Leisure and going out",     # bowling
    "4814": "Subscriptions",        # telecom
    "4899": "Subscriptions",        # streaming / pay TV
    "5815": "Subscriptions",        # digital media
    "7997": "Subscriptions",        # gyms and clubs
    "4900": "Home and bills",    # utilities
    # Pharmacies reveal health data (special category under GDPR):
    # deliberately NOT given a detailed category.
    "5912": "Other",
}

# MCC codes that are too generic: the cascade must look further.
MCC_AMBIGUOUS = {"5499", "5813", "5999", "7299", "7999", "5311", "5712"}

# Known SDD creditors (direct debits) -> category. In reality: a curated table.
SDD_CREDITORS = {
    "IT45ZZZ0000ALPENERGIE": "Home and bills",
    "IT11ZZZ0000ENERGIANORD": "Home and bills",
    "IT77ZZZ0000ACQUABZ": "Home and bills",
}

ML_CONFIDENCE_THRESHOLD = 0.70   # below this, the merchant goes to the LLM queue
LLM_BATCH_SIZE = 50              # merchants per LLM request
CROWD_VOTES_TO_LEARN = 3         # same correction from N users -> global cache
USER_NOTICE_PROB = 0.30          # chance a user fixes a wrong category they see

# Rough token estimate per LLM request of LLM_BATCH_SIZE merchants.
# Used only to report volume; multiply by the price of the model you choose.
TOKENS_IN_PER_REQUEST = 1500
TOKENS_OUT_PER_REQUEST = 600
