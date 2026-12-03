# SparkLens · Spark Challenge 2026

SparkLens is our entry to the Spark Challenge 2026. It adds automatic spending categories to
the Sparkasse ON app: every card payment, direct debit and transfer gets a category as it
arrives, with no setup from the customer. Next to the balance it shows a "real balance" (the
balance minus rent, bills and subscriptions still due before the next income) and three simple
charts of where the money goes.

This repository holds the working prototype of the categorization algorithm and the documents
we submitted.

## The challenge

The Spark Challenge 2026 is a project competition run by Sparkasse (Cassa di Risparmio di
Bolzano) together with Starting Finance Club Bolzano, the Starting Finance student club at the
Free University of Bozen-Bolzano. It ran from October to December 2026 and was open to unibz
students in teams of two or three.

Spark is the Sparkasse Group's project for people under 30: personal finance, saving, work and
career guidance. The challenge started from one question: how can young people be prepared for
the financial and professional choices ahead of them? Each team had to pick a concrete need of
people under 30 and design a response that Spark could actually deliver. The rules asked for
three things:

1. it is designed for people under 30, with a specific target group;
2. it is feasible for a bank, given its costs, timing and regulatory constraints;
3. it is worked out down to the operational plan, not left as an idea.

The submission was a PDF of at most 15 pages in English, covering the problem, the proposal,
the implementation and the expected results. Attachments such as mockups and prototypes were
allowed. The jury scored relevance to young people (25 points), feasibility in a bank (25),
originality (20), completeness (20) and presentation (10). Finalists then pitched their project
on 21 December 2026.

## Why SparkLens

Young people check their balance but often can't say where their money goes. The surveys we
cite in the project document point the same way: 72% of 18-25 year-olds without a job can't
cover their monthly expenses, partly because they lose track of what comes in and what goes out,
and about half of the young people in another survey keep no monthly budget at all.

The bank already has what is needed to fix this. Every payment arrives with a merchant name, a
date, an amount and a merchant category code (MCC) from the card network. SparkLens turns that
data into a picture of your spending, inside the app young customers already use, without
connecting third-party services or asking them to label anything. It doesn't set budgets for
anyone. It shows the numbers, and planning is left to the customer.

The prototype in this repo is there to show the idea is feasible. On a real 13-month statement it
categorizes 83-85% of card payments on its own, and 99.8% of those are right. See the
[prototype README](spark_prototype/README.md) for how that was measured and where the numbers
are optimistic.

Team: DreamTeam (Riccardo Lentini, Filippo Zanasi, Riccardo Loreggia).

## What's here

| Folder | Contents |
|---|---|
| [`spark_prototype/`](spark_prototype/) | The Python prototype, with a dashboard that runs on your computer. Its [README](spark_prototype/README.md) explains how it works and what we measured. |
| [`final_documents/`](final_documents/) | The final PDFs: project document, technical document, interface mockup. |

Short on time? Read the technical document in `final_documents/`, then try the dashboard.

## Try it

You need Python 3.10 or newer.

```bash
cd spark_prototype
pip install -r requirements.txt
python dashboard.py        # opens http://127.0.0.1:8765
```

From the dashboard you can run the simulation (made-up data, works straight away) or upload a
Revolut CSV statement and see how it gets categorized.

## Personal data

There are no bank statements or API keys in this repository. `spark_prototype/input/` and
`spark_prototype/output/real/` are empty: they fill up when you analyse your own statement, and
`.gitignore` keeps them on your computer. The same goes for the `.env` file with your keys. The
documents only quote totals and percentages.
