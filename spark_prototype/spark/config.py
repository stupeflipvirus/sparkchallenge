"""Shared configuration: categories, MCC tables, thresholds."""

CATEGORIES = [
    "Spesa alimentare",
    "Ristoranti e bar",
    "Svago e uscite",
    "Trasporti",
    "Shopping",
    "Abbonamenti",
    "Casa e bollette",
    "Altro",
]

# Categories the user budgets month by month (fixed costs are handled separately).
BUDGET_CATEGORIES = [
    "Spesa alimentare",
    "Ristoranti e bar",
    "Svago e uscite",
    "Trasporti",
    "Shopping",
    "Altro",
]

# MCC codes that identify the category on their own (level "MCC").
MCC_UNAMBIGUOUS = {
    "5411": "Spesa alimentare",   # supermarkets
    "5422": "Spesa alimentare",   # butchers
    "5462": "Spesa alimentare",   # bakeries
    "5812": "Ristoranti e bar",   # restaurants
    "5814": "Ristoranti e bar",   # fast food
    "4111": "Trasporti",          # local public transport
    "4112": "Trasporti",          # rail
    "4121": "Trasporti",          # taxi
    "5541": "Trasporti",          # fuel
    "7523": "Trasporti",          # parking
    "5251": "Shopping",           # hardware
    "5651": "Shopping",           # clothing
    "5661": "Shopping",           # shoes
    "5732": "Shopping",           # electronics
    "5941": "Shopping",           # sporting goods
    "5942": "Shopping",           # books
    "7832": "Svago e uscite",     # cinema
    "7922": "Svago e uscite",     # theatre
    "7933": "Svago e uscite",     # bowling
    "4814": "Abbonamenti",        # telecom
    "4899": "Abbonamenti",        # streaming / pay TV
    "5815": "Abbonamenti",        # digital media
    "7997": "Abbonamenti",        # gyms and clubs
    "4900": "Casa e bollette",    # utilities
    # Pharmacies reveal health data (special category under GDPR):
    # deliberately NOT given a detailed category.
    "5912": "Altro",
}

# MCC codes that are too generic: the cascade must look further.
MCC_AMBIGUOUS = {"5499", "5813", "5999", "7299", "7999", "5311", "5712"}

# Known SDD creditors (direct debits) -> category. In reality: a curated table.
SDD_CREDITORS = {
    "IT45ZZZ0000ALPENERGIE": "Casa e bollette",
    "IT11ZZZ0000ENERGIANORD": "Casa e bollette",
    "IT77ZZZ0000ACQUABZ": "Casa e bollette",
}

ML_CONFIDENCE_THRESHOLD = 0.70   # below this, the merchant goes to the LLM queue
LLM_BATCH_SIZE = 50              # merchants per LLM request
CROWD_VOTES_TO_LEARN = 3         # same correction from N users -> global cache
USER_NOTICE_PROB = 0.30          # chance a user fixes a wrong category they see

# Rough token estimate per LLM request of LLM_BATCH_SIZE merchants.
# Used only to report volume; multiply by the price of the model you choose.
TOKENS_IN_PER_REQUEST = 1500
TOKENS_OUT_PER_REQUEST = 600
