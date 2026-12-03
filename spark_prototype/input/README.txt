PUT YOUR FILES HERE
===================

1) Revolut statement (.csv)    REQUIRED
   CSV export from Revolut (App > Account > Statement > Excel/CSV format).
   The name does not matter, but this folder must contain ONLY ONE .csv file.
   Expected columns: Type, Product, Started Date, Completed Date, Description,
   Amount, Fee, Currency, State, Balance
   Optional columns, used when present: MCC, City, Country.

2) labels_filled.xlsx          OPTIONAL (only to measure accuracy)
   Start from output/real/labels.xlsx (created by the first run),
   fill in column F and save it HERE with this exact name.

3) llm_answers.json            OPTIONAL, COMMAND LINE ONLY (corrections are better, point 4)
   Hand-written "LLM" answers for shops outside the dictionary. Format:
   {"answers": {"SHOP NAME": "Category", "OTHER SHOP": "Category > Subcategory"}}
   e.g. "DA GINO": "Restaurants and bars > Restaurants and pizzerias"

4) corrections.json            WRITTEN BY THE DASHBOARD
   The categories you choose in "Fix categories". They apply from the next
   run, to that shop and to its shortened names.
   Format: {"SHOP NAME": "Category > Subcategory"}

Then, from the spark_prototype folder:
   python run_real.py

Whatever you put here, and everything in output/real/, is your own financial data.
Both folders are in .gitignore, so git will not pick them up. Don't attach them anywhere either.
