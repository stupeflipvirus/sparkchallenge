# SparkLens · Spark Challenge

SparkLens reads the transactions on a bank account, puts each payment in its category and
uses that to compute the numbers of a personal finance dashboard: how much you can still
spend, fixed costs, budget by category, savings.

This repository holds the algorithm prototype and the documents submitted to the challenge.

## What's here

| Folder | Contents |
|---|---|
| [`spark_prototype/`](spark_prototype/) | The Python prototype, with a dashboard that runs on your computer. Its [README](spark_prototype/README.md) explains how it works and what we measured. |
| [`final_documents/`](final_documents/) | The final PDFs: project document, technical document, interface mockup. |
| [`docs/`](docs/) | Working versions in HTML and PDF: [The problem](docs/SparkLens_project_document_problem.pdf) and the [technical document](docs/SparkLens_technical_document.pdf). |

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
