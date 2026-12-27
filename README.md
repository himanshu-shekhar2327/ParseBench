# ParseBench

**Run four document parsers on the same file, see exactly where each one found the text, and find the places where they disagree.**

[![Live demo](https://img.shields.io/badge/Live_demo-parsebench.onrender.com-46E3B7?logo=render&logoColor=white)](https://parsebench.onrender.com)
![Python 3.10](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React 19 + TypeScript](https://img.shields.io/badge/React_19-TypeScript-3178C6?logo=react&logoColor=white)
![Tests](https://img.shields.io/badge/tests-273_passing-2ea44f)

> **Try it now: [parsebench.onrender.com](https://parsebench.onrender.com).** The free demo runs LiteParse only and sleeps when nobody is using it, so the first visit can take about a minute. Uploads are visible to other visitors: use sample or public documents. For all four parsers, [run it on your own computer](#quick-start).

ParseBench is a web app you run on your own computer, or [try online](#try-it-online), for comparing **LiteParse**, **Docling**, **LlamaParse** and **Azure Document Intelligence**. Upload a PDF, image or Office file and it shows you:

- **What each parser extracted:** the text, tables and output size.
- **Where on the page each parser found it:** bounding boxes drawn on the page.
- **How long each one took:** with model loading labelled separately.
- **Where the parsers read different text:** the places to check by eye, because none of them is always right.

![Two parsers compared on a scanned page. Docling's table block is red because LiteParse read that table differently, and the panel below shows both readings with the differing word in bold.](docs/images/screenshot-agreement.png)

<sub>A scanned page read by LiteParse and Docling. Green blocks: both parsers read the same text. Red: they didn't. Click a block to see both readings side by side.</sub>

### Key findings

From [the benchmark](#results-from-the-benchmark) on 25 arXiv papers and one synthetic invoice saved in 7 formats:

- **A "successful" run can miss most of the document.** Azure's free tier returned only about the first 2 pages of each paper, and still reported success. [What the agreement check caught](#what-the-agreement-check-caught)
- **Parsers agree on words more than on numbers.** LiteParse and Docling shared 96% of their words, but only 90% of their numbers.
- **Tables are the weak spot.** Every parser found 89 to 97% of the invoice fields, but none kept more than 60% of the table rows intact.
- **LiteParse was the fastest** on digital PDFs: a median of 6.0 s per paper, against about 15 s for Docling and LlamaParse.

---

## Contents

- [Why ParseBench](#why-parsebench)
- [What it does](#what-it-does)
- [Results from the benchmark](#results-from-the-benchmark)
- [How it works](#how-it-works)
- [Try it online](#try-it-online)
- [Quick start](#quick-start)
- [Using the app](#using-the-app)
- [Deploy it online (free)](#deploy-it-online-free)
- [API reference](#api-reference)
- [Tests](#tests)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Security and privacy](#security-and-privacy)
- [Limitations and next steps](#limitations-and-next-steps)

---

## Why ParseBench

Every document pipeline starts with a parser, and parsers fail in quiet ways: a table loses a column, a scanned "8" becomes a "3", page 3 is simply missing. A parse that "succeeds" can still be wrong, and you rarely have an answer key to check it against.

ParseBench makes those failures visible:

| Question | How ParseBench answers it |
|---|---|
| Which parser is fastest on my documents? | Times every run, labels the first run that loads models, and keeps a history you can sort and export. |
| Did it find the tables, titles and lists? | Draws each parser's boxes on the page, coloured by type, at block, line or word level. |
| Is the text right? | Compares the parsers with each other, place by place, and marks where they read different words or numbers. |
| Which parser should I use for this document? | Recommends one when at least three parsers ran and agree enough, and explains why in plain sentences. |
| Can I show this to my team? | A one-page PDF report, a comparison image, CSV export and a copyable summary. |

When you run it on your own computer, nothing leaves it unless you choose a cloud parser. The [live demo](#try-it-online) is a shared public server.

---

## What it does

### 1. Compare parsers side by side

Pick a document and the parsers to run. Each parser gets a card with its time, box count, text size and badges such as **Fastest**, **Most detailed boxes** and **Most text**. One page navigator moves every card, and **Export comparison image** saves the current page across all parsers as one PNG.

![Compare view: LiteParse and Docling on the same page, with boxes coloured by type, badges and a comparison table](docs/images/screenshot-boxes.png)

- **Local parsers** (LiteParse, Docling) run one at a time so they don't compete for the CPU; **cloud parsers** run in parallel.
- The first run of a local parser after the backend starts includes loading its models, and is labelled **Includes model loading**. Docling took 198 s on its first run for these screenshots, and 15 s on the next one.
- Cloud parsers use paid credits, so Compare starts with only the local parsers ticked.

### 2. See where each parser found the text

The box viewer draws a parser's boxes on the page image. Colours show the kind of content: titles, text, tables, figures, lists, headers and footers.

| Parser | Box levels | Where the boxes come from |
|---|---|---|
| LiteParse | block, line, word | layout blocks, text items, word boxes |
| Docling | block | each document item's provenance box |
| LlamaParse | block | expanded `items` from the `fast` tier |
| Azure DI | block, line, word | paragraphs, tables and figures, lines, words |

Switch between levels, hide box types, hover a box to read its text, or switch to thin **Black** outlines. **Download** gives the current page as PNG, or every page as a ZIP of clean and boxed images, or as one PDF.

### 3. Is the text right? Agreement and low confidence

ParseBench has no answer key for your documents, so it uses two signals instead.

**Agreement between parsers.** When two or more parsers have read the same document, ParseBench compares their text place by place on the page. Each card shows **Agreement 99%**: how much of its text the other parsers also read. Pick **Agreement** to colour every block:

| Colour | Meaning |
|---|---|
| 🟩 Green | The other parsers read the same text here. |
| 🟧 Amber | Partly the same. |
| 🟥 Red | Different text, a different number, or nothing read here. |
| ⬜ Grey | Too little text to check. |

Click a block to see every parser's reading, with the differing words and numbers in bold. Numbers are compared after removing formatting, so `$4,520.00` and `4520` count as the same.

<table>
<tr>
<td width="55%" valign="top">

**Low-confidence words.** Azure reports a confidence for every word, and LiteParse for the text it reads with OCR. The **Low confidence** button outlines in red everything under 80% and counts it.

In this scan, LiteParse was unsure of 7 words and drew no box at all around the "Q1 2026" column heading. That is why its table differs from Docling's in the screenshot at the top of this page.

> **Agreement is not accuracy.** Parsers can agree on the same mistake. Treat the red areas as a list of places to check by eye.

</td>
<td width="45%" valign="top">

<img src="docs/images/screenshot-low-confidence.png" alt="LiteParse word boxes on a scanned page, with 7 low-confidence words outlined in red">

</td>
</tr>
</table>

### 4. A recommendation and a one-page report

Each document gets a **Recommendation** card, built from every parser's latest successful run on it:

<table>
<tr>
<td width="62%" valign="top"><img src="docs/images/screenshot-recommendation.png" alt="Document page with the recommendation card and the table of how each parser did"></td>
<td width="38%" valign="top"><img src="docs/images/screenshot-report.png" alt="One-page PDF report with the verdict, a table of parsers and page 1"></td>
</tr>
</table>

- **Fewer than 2 successful runs:** no verdict; run more parsers first.
- **Exactly 2:** no winner, because with two parsers it can't tell which one is right. It says whether they agree (90% or more) and which is cheaper or faster.
- **3 or more:** the parser with the best agreement wins. Among parsers within 3 points of the best, the cheaper one wins, then the faster. If the best agreement is under 60%, it picks nobody.
- **A free alternative** is named when the winner is a paid parser and a free one is within 5 points.

The reasons are plain sentences built from the numbers: agreement, tables found, time, estimated cost, whether the PDF is scanned (read from its text layer) and low-confidence words. **Download report** saves the one-page PDF shown on the right; **Copy summary** copies the same as plain text.

Costs are list-price estimates in [`backend/costs.py`](backend/costs.py), each with its source: LlamaParse about $0.00125 per page on the fast tier, Azure about $0.01 per page for the layout model, and the local parsers free. Edit the file to match your own plan.

### 5. History, documents and parsers

Every parse is saved on your computer: successful, partial, failed and timed-out runs alike, with the Markdown, the boxes, the timing and one copy of the document.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/screenshot-runs-history.png" alt="Runs history: every run with document, parser, status, time and boxes"></td>
<td width="50%" valign="top"><img src="docs/images/screenshot-parsers.png" alt="Parsers page: which parsers are ready, their box levels, run counts and median times"></td>
</tr>
</table>

- **Runs history:** search, filter and sort; tick 2 to 4 runs of one document and **Compare selected** without re-running anything; **Export CSV**.
- **Documents:** each document with a page-one thumbnail, how every parser did on it, every run, the recommendation and the report.
- **Parsers:** whether each parser is ready (missing environment variables are named, never their values), its box levels, your run counts and its median time.

### 6. Time limits

Every parser stops at **10 minutes**, and a timer shows how long a parse has been running. After 2 minutes, a note explains that scanned pages are slow to read on a CPU.

- **Docling** stops between page batches, keeps the pages it finished and saves the run as **Partial**, for example "stopped at the 10-minute limit after 6 of 40 pages".
- **LiteParse** is stopped and the run is saved as **Timed out**.
- **LlamaParse** and **Azure**: ParseBench stops waiting and saves **Timed out**. The job may still finish, and be billed, on the provider's side.

### 7. Benchmark page

The **Benchmark** page runs one parser on one file and charts the saved batch results described below.

![Benchmark page with latency and invoice-accuracy charts from the saved results](docs/images/screenshot-benchmark.png)

---

## Results from the benchmark

All four parsers were run once on the same 32 documents, using the batch scripts in [`scripts/`](scripts/). The raw results are the CSV files in [`results/`](results/), and the charts below are drawn from them by [`scripts/make_readme_charts.py`](scripts/make_readme_charts.py).

| Set | Documents | What it is |
|---|---|---|
| Research papers | 25 | Digital PDFs from arXiv, 9 to 42 pages each, 602 pages in total |
| Synthetic invoice | 7 | One invoice with a known answer, saved as a digital PDF, a scanned PDF, a PNG, a scanned PNG, DOCX, PPTX and XLSX |

LlamaParse ran on its `fast` tier and Azure on the `prebuilt-layout` model.

### Did each parser finish?

| Parser | Succeeded | Failed | Format not supported |
|---|---:|---:|---:|
| LiteParse | 32 | 0 | 0 |
| Docling | 32 | 0 | 0 |
| LlamaParse | 32 | 0 | 0 |
| Azure DI | 27 | 2 | 3 (DOCX, PPTX, XLSX) |

Azure's two failures were a 5.4 MB paper it rejected as too large, and one network (SSL) error.

### Speed

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chart-latency-dark.svg">
  <img alt="Dot plot of seconds per research paper for each parser. Medians: LiteParse 6.0 s, Docling 15.3 s, LlamaParse 14.4 s, Azure 8.9 s (Azure read only about 2 pages per paper)." src="docs/images/chart-latency-light.svg" width="760">
</picture>

| Parser | Median per paper | Median per page | Slowest paper |
|---|---:|---:|---:|
| LiteParse | 6.0 s | 0.36 s | 41.2 s (first of the batch) |
| Docling | 15.3 s | 0.71 s | 99.0 s (first of the batch) |
| LlamaParse | 14.4 s | 0.63 s | 39.3 s |
| Azure DI* | 8.9 s | not comparable | 19.1 s |

<sub>* Azure returned only about the first 2 pages of each paper; see [What the agreement check caught](#what-the-agreement-check-caught).</sub>

- **LiteParse was the fastest** on digital PDFs: half of the papers took 6 seconds or less.
- **Docling and LlamaParse took about the same time.** Docling's time is all local CPU, while LlamaParse's includes the upload, the queue and the network.
- **The first document of a batch is slow** for the local parsers, because it includes loading the models. The app labels these runs.

The time for each invoice version, in seconds:

| Invoice version | LiteParse | Docling | LlamaParse | Azure DI |
|---|---:|---:|---:|---:|
| Digital PDF | 1.3 | 0.9 | 2.8 | 11.1 |
| Scanned PDF | 1.1 | 0.8 | 3.5 | 14.4 |
| PNG | 1.3 | 1.2 | 2.9 | 19.1 |
| Scanned PNG | 1.2 | 0.8 | 5.3 | 17.9 |
| DOCX | 11.5 | 0.4 | 2.9 | not supported |
| PPTX | 10.6 | 0.1 | 3.1 | not supported |
| XLSX | 9.7 | 0.1 | 3.0 | not supported |

LiteParse took about 10 seconds on each Office file, against about 1 second on PDFs and images. Docling read Office files in well under a second.

### How much the parsers agree

For every paper, [`scripts/compute_text_agreement.py`](scripts/compute_text_agreement.py) compares two parsers' whole outputs, using the same tokenizer as the app's agreement view. The results are in [`results/parser_text_agreement.csv`](results/parser_text_agreement.csv).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chart-agreement-dark.svg">
  <img alt="Bar chart of median text agreement between pairs of parsers on 25 papers: LiteParse and LlamaParse 99%, Docling and LlamaParse 96%, LiteParse and Docling 96%; pairs with Azure 17 to 18%. Numbers only: 98%, 91%, 90%, and 7 to 8% with Azure." src="docs/images/chart-agreement-light.svg" width="760">
</picture>

| Pair | All words and numbers | Numbers only | Lowest paper (all words) |
|---|---:|---:|---:|
| LiteParse ↔ LlamaParse | 98.9% | 98.1% | 95.6% |
| Docling ↔ LlamaParse | 96.4% | 91.3% | 87.1% |
| LiteParse ↔ Docling | 96.4% | 90.4% | 86.2% |
| Each parser ↔ Azure DI* | 17.5–18.1% | 7.1–8.5% | 8.2–10.0% |

- **LiteParse, Docling and LlamaParse read nearly the same words.** For each pair of the three, half of the papers agree at 96% or more.
- **Numbers agree less than words.** Docling and LiteParse share 96% of their words but only 90% of their numbers. Table cells, equations and references are where parsers differ, and numbers are often what matters most. This is why the app marks a block red when a number is missing.

### What the agreement check caught

The low Azure scores did not mean Azure misread the papers: they exposed a problem in the benchmark itself. For a 23-page paper, Azure returned about 8 KB of text, against 80 KB from the other parsers, and stopped in section 2.1, around page 2. All 23 papers Azure read gave 7 to 10 KB, against 30 to 170 KB from the others.

This fits Azure's **free (F0) tier**, which reads only the first 2 pages of a document and accepts files up to 4 MB. The file-size limit would also explain the rejected 5.4 MB paper. So, in this benchmark:

- Azure's times on the research papers cover about 2 pages, not whole papers, and can't be compared with the other parsers.
- Azure's invoice results are unaffected, because the invoice has one page.

A fair Azure benchmark needs a paid (S0) resource and a re-run, which costs money. The finding stays here on purpose, because it is exactly the kind of quiet failure ParseBench is built to surface: a run can report "success" while missing most of the document.

### Checks against a known answer

The synthetic invoice has a known answer ([`results/ground_truth.json`](results/ground_truth.json)), so for this one document ParseBench can measure accuracy, not just agreement.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chart-invoice-accuracy-dark.svg">
  <img alt="Bar charts of invoice checks passed. Fields found: LiteParse 91%, Docling 97%, LlamaParse 94%, Azure 89%. Table rows kept intact: LiteParse 40%, Docling 60%, LlamaParse 60%, Azure 38%." src="docs/images/chart-invoice-accuracy-light.svg" width="760">
</picture>

| Parser | Invoice fields found | Table rows kept intact |
|---|---:|---:|
| LiteParse | 32 / 35 (91%) | 4 / 10 (40%) |
| Docling | 34 / 35 (97%) | 6 / 10 (60%) |
| LlamaParse | 33 / 35 (94%) | 6 / 10 (60%) |
| Azure DI | 25 / 28 (89%) | 3 / 8 (38%) |

- **Fields** are 7 values: vendor, invoice number, date, customer, subtotal, tax and total. Each was looked for in 5 versions of the invoice (DOCX, XLSX, PPTX, PNG and scanned PDF), or in 4 for Azure (PDF, 2 PNGs and scanned PDF), which reads no Office files.
- **Table rows** are the 2 line items. A row passes only when its description, quantity, unit price and amount all stay together in one row.
- **Every parser found most fields, but no parser kept more than 60% of the table rows intact.** Finding a number is easier than keeping it in the right row and column, so check tables by eye before trusting them.

### How far to trust these numbers

- **These are observations, not averages.** Each document was parsed once, on one machine, and cloud times include the network and the provider's queue.
- **The invoice checks are one small, synthetic test** (at most 45 checks per parser), not a measure of overall accuracy.
- **Agreement is not accuracy.** Parsers can share a mistake, and agreement can't tell you which of two different readings is right.
- **The app and this README count over different documents.** The app's Benchmark page shows medians over all 32 documents, while the speed chart above uses the 25 papers only.

To redraw the charts after new batch runs:

```bash
python scripts/compute_text_agreement.py   # needs the batch outputs in outputs/
python scripts/make_readme_charts.py       # reads results/, writes docs/images/
```

<sub>The screenshots in this README use a fictional two-page report and a scanned copy of it, parsed with the two free local parsers. No real documents were used.</sub>

---

## How it works

### Architecture

```mermaid
flowchart LR
    UI["React + TypeScript app<br/>Vite, port 5173"] -->|"upload, parse, browse"| API["FastAPI backend<br/>port 8000"]
    API --> LP["LiteParse<br/>local"]
    API --> DL["Docling<br/>local"]
    API -->|HTTPS| LL["LlamaParse<br/>cloud"]
    API -->|HTTPS| AZ["Azure Document Intelligence<br/>cloud"]
    API --> DB[("Run history<br/>data/parsebench.db")]
    API --> DOCS[("Document copies<br/>data/documents/")]
    API --> RES[("Batch results<br/>results/*.csv")]
```

### What happens when you parse a file

```mermaid
flowchart LR
    A["Upload"] --> B{"Supported format,<br/>20 MB or less?"}
    B -- no --> X["Rejected, not saved"]
    B -- yes --> C["Run the parser<br/>10-minute limit,<br/>one local parser at a time"]
    C --> D["Convert its boxes to one format<br/>page fractions 0 to 1, top-left origin"]
    D --> E["Save the run<br/>Markdown, boxes, time, status"]
    E --> F["Show text, boxes, time<br/>and agreement with other runs"]
```

Every parser's boxes are converted into one shared format, so the viewer, the agreement check and the downloads work the same way for all four parsers:

```json
{ "page": 1, "x0": 0.12, "y0": 0.08, "x1": 0.88, "y1": 0.11,
  "kind": "title", "level": "block", "text": "Q3 2026 Report", "confidence": 0.97 }
```

### How agreement is computed

```mermaid
flowchart TD
    A["Saved runs of one document<br/>from 2 to 4 parsers"] --> B["Regions: each run's largest boxes<br/>Pieces: each run's smallest boxes"]
    B --> C["Text to tokens: lowercase words and numbers<br/>4,520.00 and 4520 are the same"]
    C --> D["For each region, take what every<br/>other parser read in the same place"]
    D --> E{"Share of this region's tokens<br/>the other parser also read"}
    E -->|"90% or more, all numbers found"| G["Agree"]
    E -->|"under 60%, or a number missing"| R["Disagree"]
    E -->|"in between"| M["Mixed"]
```

- A region is **green** when every other parser agrees, **red** when at least half of them disagree or read nothing there, and **amber** otherwise. A region with fewer than 2 tokens is not checked.
- A piece of text belongs to a region when at least half of it lies inside the region.
- A run's **Agreement %** is how much its words overlap with each other run's words (an F1 score), page by page on the pages they share, averaged.
- The comparison reads saved runs only: it never calls a parser again or spends credits.

The code is in [`backend/agreement.py`](backend/agreement.py) and [`backend/recommend.py`](backend/recommend.py).

---

## Try it online

**[parsebench.onrender.com](https://parsebench.onrender.com)** runs the whole app on Render's free plan.

| On the live demo | On your own computer |
|---|---|
| LiteParse only: the free plan's 512 MB of memory is too little for Docling, and cloud keys are never put on a public server | All four parsers, with your own keys for LlamaParse and Azure |
| Every visitor shares one history, and documents are deleted 24 hours after their last run | Your history stays in `data/` until you delete it |
| Sleeps after 15 minutes without visitors; the next visit takes about a minute | Always on while the backend runs |

On the demo, LiteParse read the synthetic invoice in about 2 seconds as a PDF, 5 seconds as an image (with OCR) and 11 seconds as a Word file. Don't upload private documents: everything on the demo is visible to other visitors. [Deploy it online](#deploy-it-online-free) explains how to run your own copy.

---

## Quick start

**Requirements:** Python 3.10 or later, Node.js 22 or later, and Git. Tested with Python 3.10 and Node 22 on Ubuntu 22.04 under WSL. Docling's dependencies are large, and it downloads its models the first time it runs.

### 1. Install

```bash
git clone https://github.com/himanshu-shekhar2327/ParseBench.git
cd ParseBench

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd frontend && npm install && cd ..
```

### 2. Add cloud keys (optional)

LiteParse and Docling need no keys. For the cloud parsers, copy the template and fill in the ones you want:

```bash
cp .env.example .env
```

| Variable | Used by |
|---|---|
| `LLAMA_CLOUD_API_KEY` | LlamaParse |
| `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT` | Azure Document Intelligence |
| `AZURE_DOCUMENT_INTELLIGENCE_KEY` | Azure Document Intelligence |
| `PARSEBENCH_DATA_DIR` | Optional: where run history is kept (default `data/`) |

Cloud parsers bill per page. A parser without its keys shows as **not ready** on the Parsers page.

### 3. Run

In two terminals, from the repository root:

```bash
# Terminal 1: backend
source .venv/bin/activate
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
# Terminal 2: frontend
cd frontend
npm run dev
```

Open **http://localhost:5173**. The API docs are at http://127.0.0.1:8000/docs and the health check is at http://127.0.0.1:8000/api/health.

---

## Using the app

1. **Benchmark:** upload a file, pick one parser and read its text, boxes and metrics.
2. **Compare:** pick a document and several parsers, and run them side by side.
3. **Documents:** open a document to see how each parser did, its recommendation and its report.
4. **Runs history:** find any earlier run, compare saved runs, or export them as CSV.
5. **Parsers:** check which parsers are ready and which file types each one accepts.

**Where your data lives.** History is kept in `data/`, which is git-ignored: `data/parsebench.db` holds the runs and `data/documents/` holds one copy of each document you ran. Delete runs or documents in the app, or stop the backend and delete `data/`. To keep a separate history for demos, start the backend with `PARSEBENCH_DATA_DIR=data-demo` (also git-ignored).

**File types.** PDFs and images get boxes; DOCX, XLSX and PPTX parse to text only, because they have no page geometry. Uploads are limited to 20 MB, and the box viewer renders up to 30 pages per document.

---

## Deploy it online (free)

The app runs in one container: the backend serves the built frontend, on the port in `PORT` (7860 when `PORT` is unset). Cloud parser keys are never sent, so online it runs the local parsers only. Parsers the server can't run are greyed out in Benchmark and Compare.

| Option | Parsers | Card needed | Image |
|---|---|---|---|
| [Render](#render-free-no-card-liteparse-only) | LiteParse | No | `Dockerfile.liteparse` |
| [Google Cloud Run](#google-cloud-run-free-tier) | LiteParse and Docling | Yes | `Dockerfile` |
| [Hugging Face Space](#hugging-face-space-needs-pro) | LiteParse and Docling | PRO subscription | `Dockerfile` |

### Render (free, no card, LiteParse only)

Render's free plan has 512 MB of memory: enough for LiteParse, too little for Docling's models. `render.yaml` describes the service and `Dockerfile.liteparse` builds an image without Docling or PyTorch. The [live demo](https://parsebench.onrender.com) runs this way.

1. Push your branch to GitHub.
2. Sign up at https://render.com with your GitHub account.
3. Choose **New → Blueprint**, connect the ParseBench repository and pick the branch. Render reads `render.yaml` and shows one free web service, `parsebench`. Click **Apply**.
4. Follow the build in the service's **Logs**. The build checks that LiteParse runs before the app goes live. The app then runs at `https://parsebench-….onrender.com`, and Render rebuilds it on every push to that branch.

**What to expect on the free plan:**
- **It sleeps.** After 15 minutes without visitors the service stops; the next visit waits about a minute for it to start.
- **It is slower than your computer.** A free instance gets a small share of one CPU. Word, Excel and PowerPoint files are slowest, because LibreOffice converts them first.
- **Memory is tight.** The image sets `PARSEBENCH_LOW_MEMORY=1`, which stops LiteParse's worker after every run. Measured locally on a 14.5 MB, 16-page PDF followed by a Word file, that keeps the peak at about 420 MB of the 512 MB. Much bigger documents can still run out of memory, and Render then restarts the service.

### Google Cloud Run (free tier)

Cloud Run starts the container when someone visits and stops it when nobody has for a while, so a demo fits in the monthly free tier.

1. At https://console.cloud.google.com create a project and link a billing account. Google asks for a card even for the free tier. Then add a budget alert under **Billing → Budgets & alerts**, for example $1, so you get an email if anything starts to cost money.
2. Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install), then sign in from your terminal:

   ```bash
   gcloud auth login
   gcloud config set project <your-project-id>
   ```
3. Commit your changes, then deploy the committed code:

   ```bash
   bash scripts/deploy_cloudrun.sh
   ```

   The script turns on the Cloud Run, Cloud Build and Artifact Registry services, builds the image in Cloud Build from the files committed at `HEAD`, and deploys it. Your `.env`, `data/` and other untracked files are never sent. Add `--dry-run` to see the files and the commands without running anything. To make visitors enter a password, set `PARSEBENCH_PASSWORD` in your shell before running it.
4. The first build installs PyTorch, Docling and LibreOffice and downloads the parsers' models into the image, so it can take 20 minutes or more. The script then prints the app's address, `https://parsebench-….run.app`.

| Setting | Value | Why |
|---|---|---|
| Instances | 0 to 1 | Nothing runs, or is billed, while nobody visits. At most one copy runs, which caps the bill. |
| CPU billing | only during requests | An idle instance costs nothing. |
| CPU and memory | 2 vCPU, 4 GiB | Docling's models need the memory. |
| Request time limit | 15 minutes | Longer than ParseBench's own 10-minute parser limit, so partial results still come back. |
| Images kept | the newest 2 | Image storage over 0.5 GB is billed. |

**What it costs:** at the time of writing, Cloud Run's free tier is 180,000 vCPU-seconds and 360,000 GiB-seconds a month. With these settings that is about 25 hours of parsing a month. Storing the image costs a few cents a month beyond the free 0.5 GB. Prices change, so check https://cloud.google.com/run/pricing. Anyone with the address can use a public demo; the budget alert tells you if use goes past the free tier, and `PARSEBENCH_PASSWORD` keeps strangers out.

**The first visit after a quiet spell is slow:** the instance has to start, and the first Docling run loads its models.

### Hugging Face Space (needs PRO)

Hugging Face now requires a PRO subscription to run Docker Spaces, even on the free CPU basic hardware. With PRO:

1. Create a token with **write** access at https://huggingface.co/settings/tokens, and sign in from your terminal: `.venv/bin/hf auth login`. Paste the token only there.
2. Commit your changes, then run `HF_CLI=.venv/bin/hf bash scripts/deploy_huggingface.sh <your-username>/parsebench`. The script creates the Space (public) if it doesn't exist, adds the Space settings to the top of its README, and uploads only the files committed at `HEAD`. Add `--dry-run` to list the files without uploading anything.
3. Follow the build in the Space's **Logs** tab. The app then runs at `https://<your-username>-parsebench.hf.space`.

### What a public demo means

- **Every visitor shares one history.** The image sets `PARSEBENCH_PUBLIC_DEMO=1`, so the app shows a banner saying that uploads are visible to other visitors. Each document is deleted 24 hours after its last run.
- **History is not kept.** Render and a Space lose their files when the service sleeps, restarts or rebuilds; Cloud Run keeps files in memory and loses them when the instance stops.
- **Cloud Run refuses uploads over 32 MB.**
- **Don't add cloud parser keys to a public demo:** any visitor could spend them. To run the cloud parsers online, set `PARSEBENCH_PASSWORD` first. The app then asks every visitor for that password, with any user name.

| Variable | Set in the image to | What it does |
|---|---|---|
| `PORT` | not set (Cloud Run sets 8080) | The port to listen on; 7860 when unset. |
| `PARSEBENCH_FRONTEND_DIR` | `/home/user/app/frontend/dist` | The built frontend, served at `/`. Unset when you develop locally. |
| `PARSEBENCH_DATA_DIR` | `/home/user/data` | Where history is kept. |
| `PARSEBENCH_PUBLIC_DEMO` | `1` | Shows the shared-history banner and deletes old documents. |
| `PARSEBENCH_KEEP_HOURS` | `24` | Hours after a document's last run before it is deleted (public demo only). |
| `PARSEBENCH_PASSWORD` | not set | When set, every request except `/api/health` needs this password (HTTP Basic). |
| `PARSEBENCH_LOW_MEMORY` | `1` in `Dockerfile.liteparse`, not set in `Dockerfile` | Stops LiteParse's worker after every run, so it doesn't keep memory between runs. Every run then counts as a cold start. |

Both images run on any Docker host:

```bash
docker build -t parsebench .                                  # LiteParse and Docling
docker build -f Dockerfile.liteparse -t parsebench-lite .     # LiteParse only
docker run -p 7860:7860 parsebench                            # then open http://localhost:7860
```

---

## API reference

Full interactive docs are at `/docs` while the backend runs.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/parse/{parser_id}` | Parse an uploaded file and save the run. Returns Markdown, boxes, time, table count and `run_id`. |
| `POST` | `/api/pages` | Render a PDF's pages (or an image) as JPEGs for the viewer. |
| `GET` | `/api/parsers` | Readiness, box levels, formats and run statistics per parser. |
| `GET` | `/api/benchmark/summary` | Batch benchmark metrics from `results/`. |
| `GET` | `/api/runs` | Saved runs; filter with `q`, `parser`, `status` and `document`; sort and page through them. |
| `GET` | `/api/runs/export.csv` | The matching runs as CSV. |
| `GET` `DELETE` | `/api/runs/{id}` | One run with its output and boxes, or delete it. |
| `GET` | `/api/runs/{id}/annotated` | The run's pages with boxes drawn, as ZIP or PDF (`format`, `style`, `level`, `hide`). |
| `GET` | `/api/documents` | Documents that have been run. |
| `GET` `DELETE` | `/api/documents/{id}` | One document and its runs, or delete it. |
| `GET` | `/api/documents/{id}/file`, `/pages`, `/thumbnail` | The stored copy, its pages and a page-one thumbnail. |
| `GET` | `/api/documents/{id}/recommendation` | The verdict, its reasons, the document type and one row per parser. |
| `GET` | `/api/documents/{id}/report.pdf` | The one-page PDF report. |
| `GET` | `/api/agreement?runs=12,13,14` | Compare 2 to 4 saved runs of one document. |
| `GET` | `/api/samples`, `/api/samples/file` | Sample documents in `documents/`. |
| `GET` | `/api/config` | Whether this server is a public demo, and how long it keeps documents. |
| `GET` | `/api/health` | Health check. |

---

## Tests

```bash
# Backend: 209 tests (unittest)
python -m unittest discover -s tests -t .

# Frontend: 64 tests, then the type check and lint
cd frontend
npm test
npm run build
npm run lint
```

The tests use fake parser responses, so they need no API keys and make no cloud calls. The backend tests keep their history in a temporary folder, never in `data/`. They cover:
- the box conversion for each parser;
- the agreement rules and the recommendation rules;
- the PDF report;
- the time limits;
- run history;
- the API endpoints;
- deployment: serving the frontend, the password, deleting old demo documents, the Cloud Run script, the LiteParse-only image and its low-memory mode;
- the app greying out parsers the server can't run.

---

## Project structure

```text
ParseBench/
├── backend/
│   ├── main.py               # parse endpoint, parser registry, time limits, run saving
│   ├── boxes.py              # each parser's boxes → one shared format
│   ├── history.py            # SQLite run history and stored documents
│   ├── library_api.py        # runs, documents, agreement, recommendation and report endpoints
│   ├── agreement.py          # where parsers read the same text, and agreement scores
│   ├── recommend.py          # the per-document recommendation
│   ├── report.py             # the one-page PDF report
│   ├── doctype.py            # digital, scanned or mixed PDF
│   ├── costs.py              # estimated price per page (edit to match your plan)
│   ├── pages.py, annotate.py # page images, and boxes drawn on them
│   ├── deploy.py             # serving the built frontend, password, public-demo cleanup
│   └── benchmark_metrics.py  # batch results for the Benchmark page
├── parsers/                  # one runner per parser
├── frontend/src/
│   ├── components/           # BoxViewer, CompareView, DocumentsView, RunsHistoryView, ...
│   └── lib/                  # API client, agreement and recommendation helpers
├── scripts/                  # batch benchmark, evaluation, README charts and deployment
├── results/                  # batch benchmark CSVs and the invoice answer key
├── tests/                    # backend tests
├── docs/
│   ├── images/               # README charts and screenshots
│   └── superpowers/          # design notes and implementation plans
├── documents/                # sample documents (git-ignored)
├── data/                     # your run history (git-ignored)
├── Dockerfile                # one container for Cloud Run, a Hugging Face Space or any Docker host
├── Dockerfile.liteparse      # LiteParse-only image for small free hosts (Render)
├── render.yaml               # Render Blueprint for the LiteParse-only image
├── requirements.txt
├── requirements-lite.txt     # requirements.txt without Docling
└── .env.example
```

---

## Troubleshooting

| Problem | What to check |
|---|---|
| The app says **Failed to fetch** | Is the backend running? Open http://127.0.0.1:8000/api/health. |
| Port 5173 is taken | Vite picks another port: use the URL it prints. The backend accepts the app only on ports 5173 and 5174. |
| The first Docling run is very slow | It is loading its models, which can take minutes the first time. Later runs are much faster. |
| A parser stops after 10 minutes | That is the time limit. Docling keeps the finished pages as **Partial**; try fewer pages or a digital PDF. |
| A cloud parser fails | Check the keys in `.env`, the endpoint, your quota and the network. The backend terminal shows the exact error. |
| No boxes for a DOCX, XLSX or PPTX | Expected: Office files have no page geometry. Export them to PDF to see boxes. |
| Azure reads only 2 pages | You are probably on the free (F0) tier, which reads only the first 2 pages. |

---

## Security and privacy

- **Never commit `.env`.** It is git-ignored; only `.env.example`, with placeholders, is in the repository.
- **Keys stay on the backend.** The frontend never sees them, and the Parsers page shows only the names of missing variables.
- **Documents stay on your computer** when you run it locally, unless you pick a cloud parser, which uploads the file to that provider.
- **On the live demo, uploads go to a shared public server.** Other visitors can see them until they are deleted, 24 hours after their last run.
- **Run history keeps a copy of every document you run** in `data/documents/`. Delete what you should not keep.
- **A public deployment shares everything with every visitor:** documents, runs and any cloud keys you give it. Read [Deploy it online](#deploy-it-online-free) first.
- **If a key is ever exposed, revoke or rotate it.** Deleting it from the latest commit is not enough.

---

## Limitations and next steps

**Current limitations:**
- Agreement needs at least two parsers with boxes, and it can't tell which of two different readings is right.
- Large blocks, such as a whole table in one Docling or LlamaParse box, make agreement coarse: one wrong cell turns the whole block red.
- The batch benchmark ran each document once, and Azure's research-paper results are limited by the free tier.
- Boxes are available for PDFs and images only.
- The free live demo runs LiteParse only, because Render's free plan has too little memory for Docling.

**Possible next steps:**
- A small set of documents with verified answers, to measure accuracy as well as agreement.
- Repeated timing runs, reported with their spread.
- Scoring tables cell by cell.
- Re-running the Azure benchmark on a paid tier.
- An AWS Textract integration.
