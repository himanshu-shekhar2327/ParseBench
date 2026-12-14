# ParseBench --- Document Parser Benchmarking Platform

An interactive platform for evaluating document parsers side by side,
with a focus on **extraction quality, table preservation, processing
latency, and reliability**.

ParseBench brings four parser integrations into one local web
application so users can upload a document, choose a parser, inspect the
extracted content, and review available performance metrics.

> **Status:** Local development application. It is not deployed as a
> hosted service.
>
> **Important:** Parser output quality depends on the document, scan
> quality, layout, parser configuration, and external-service
> availability. A successful parse does not guarantee correct
> extraction.

## Table of contents

-   [Highlights](#highlights)
-   [Supported parsers](#supported-parsers)
-   [Technology stack](#technology-stack)
-   [Architecture](#architecture)
-   [Requirements](#requirements)
-   [Local setup](#local-setup)
-   [Configure API credentials](#configure-api-credentials)
-   [Run the application](#run-the-application)
-   [Use the application](#use-the-application)
-   [Bounding boxes and compare mode](#bounding-boxes-and-compare-mode)
-   [Is the text right? Agreement, confidence and the
    recommendation](#is-the-text-right-agreement-confidence-and-the-recommendation)
-   [Runs history, documents and parsers](#runs-history-documents-and-parsers)
-   [Run the tests](#run-the-tests)
-   [Benchmark methodology and
    metrics](#benchmark-methodology-and-metrics)
-   [Project structure](#project-structure)
-   [Troubleshooting](#troubleshooting)
-   [Security](#security)
-   [Limitations and future
    improvements](#limitations-and-future-improvements)

## Highlights

-   **Interactive document upload:** Upload a supported document through
    the web interface.
-   **Parser selection:** Choose among LiteParse, Docling, LlamaParse,
    and Azure Document Intelligence.
-   **Extracted-output inspection:** Review the text or structured
    output returned by the selected parser.
-   **Bounding-box viewer:** See where each parser found titles, text,
    tables, figures and lists, drawn on the document's pages.
-   **Compare mode:** Run several parsers on the same file and see their
    boxes, speed and output side by side, with "Fastest", "Most detailed
    boxes" and "Most text" badges and a one-click comparison image.
-   **Correctness signals:** See where the parsers read different text
    (agreement colours and scores) and which words a parser was unsure
    of, then get a recommendation and a one-page report per document.
-   **Benchmark charts:** Latency and invoice-accuracy charts for the
    saved benchmark results.
-   **Latency reporting:** Inspect processing time for individual runs.
-   **Historical benchmark view:** Load saved benchmark metrics from CSV
    files in `results/`.
-   **Targeted invoice diagnostics:** Review selected invoice-field
    recovery and table-preservation checks where benchmark data is
    available.
-   **Local-first workflow:** Run the frontend and API on your own
    machine without deploying the application.

## Supported parsers

  -----------------------------------------------------------------------
  Parser                  Execution type          Notes
  ----------------------- ----------------------- -----------------------
  LiteParse               Local                   Invoked through the
                                                  `lit` command-line
                                                  interface. Local
                                                  package installation is
                                                  required.

  Docling                 Local                   Uses Docling's document
                                                  conversion
                                                  functionality. Its
                                                  dependencies can be
                                                  substantial.

  LlamaParse              Cloud API               Requires a valid Llama
                                                  Cloud API key and
                                                  network access.

  Azure Document          Cloud API               Requires an Azure
  Intelligence                                    Document Intelligence
                                                  endpoint and key.
  -----------------------------------------------------------------------

Supported file formats and parser-specific behaviour are defined by the
application configuration. Not every parser necessarily supports every
format or document feature.

**AWS Textract is not listed as a currently integrated parser in this
version of the README.** Add it to the supported-parsers list only after
its implementation has been completed and tested.

## Technology stack

-   **Frontend:** React, TypeScript, Vite
-   **Backend:** Python, FastAPI, Uvicorn
-   **Benchmark history:** CSV files
-   **Local parsing:** LiteParse, Docling
-   **Cloud parsing:** LlamaParse, Azure Document Intelligence

## Architecture

``` text
User
 |
 v
React + TypeScript frontend (Vite)
 |
 | HTTP requests / document upload
 v
FastAPI backend
 |
 +--> LiteParse CLI
 |
 +--> Docling
 |
 +--> LlamaParse API
 |
 +--> Azure Document Intelligence API
 |
 v
Extracted output + run metrics
```

Historical benchmark metrics are read from saved CSV files. The frontend
communicates with the backend API; parser execution and result handling
are performed by the backend.

## Requirements

Install the following before starting:

-   Git
-   Python 3.10 or a compatible version supported by the project's
    parser dependencies
-   Node.js and npm
-   Internet access for installing packages and using cloud-based
    parsers
-   API credentials for the cloud parsers you plan to use

**Platform note:** The commands below use a Bash shell, such as WSL
Ubuntu on Windows or Linux. Local parser dependencies may require
additional system libraries and disk space.

## Local setup

### 1. Clone the repository

``` bash
git clone https://github.com/himanshu-shekhar2327/ParseBench.git
cd ParseBench
```

If you already cloned the repository, navigate to its directory instead.

### 2. Create and activate a Python virtual environment

Run these commands from the repository root:

``` bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Install backend dependencies:

``` bash
pip install -r requirements.txt
```

If installation fails, check the Python version and the error message
for the specific parser dependency. Some local parsing libraries have
large dependencies and may need additional system packages.

### 3. Configure environment variables

Create a local `.env` file from the example:

``` bash
cp .env.example .env
```

Open `.env` and fill in the values required for the cloud parsers you
intend to use. See [Configure API
credentials](#configure-api-credentials).

Do not commit `.env`.

### 4. Install frontend dependencies

Open a second terminal, then run:

``` bash
cd frontend
npm install
```

## Configure API credentials

The cloud integrations use environment variables configured for the
backend. The current documented variable names are:

``` dotenv
LLAMA_CLOUD_API_KEY=replace_with_your_llama_cloud_key
AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=https://your-resource.cognitiveservices.azure.com/
AZURE_DOCUMENT_INTELLIGENCE_KEY=replace_with_your_azure_key
```

These are **placeholders, not real credentials**. Use the exact variable
names expected by the implementation and `.env.example`.

-   LiteParse and Docling may be run locally, but their package and
    system requirements must be installed.
-   LlamaParse requires a valid Llama Cloud API key.
-   Azure Document Intelligence requires a valid endpoint and key.
-   AWS Textract credentials should be configured only if an AWS
    Textract integration is implemented and the project is explicitly
    configured to use it.

If a cloud key is unavailable, the corresponding parser may fail. Cloud
provider usage may incur charges.

## Run the application

Keep the backend and frontend running in separate terminals.

### Terminal 1 --- Backend

From the repository root, with `.venv` activated:

``` bash
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Useful backend URLs:

-   **API health check:** http://127.0.0.1:8000/api/health
-   **Interactive API documentation:** http://127.0.0.1:8000/docs
-   **Historical benchmark summary:**
    http://127.0.0.1:8000/api/benchmark/summary

The health endpoint should return a JSON response indicating that the
service is healthy.

### Terminal 2 --- Frontend

From the repository root:

``` bash
cd frontend
npm run dev
```

Open the local URL printed by Vite. The default is usually:

http://localhost:5173

If port `5173` is already in use, Vite may select another port, such as
`5174`. Use the exact URL printed in the terminal. The backend's CORS
configuration must allow the frontend origin you use.

## Use the application

1.  Open the local frontend URL.
2.  Upload a supported document. The current API enforces a 20 MB upload
    limit.
3.  Select a parser.
4.  Select an output format if the interface offers one.
5.  Start the parsing run.
6.  Inspect the extracted output and reported processing metrics.
7.  Use the historical benchmark section to review saved results where
    available.
8.  Open **Runs history** or **Documents** to go back to any earlier run.

Use documents you are authorized to process. Review extracted content
before relying on it for business or financial decisions.

### Time limits

Every parser stops at **10 minutes**. While a parse runs, the Run button
(and each Compare card) shows how long it has been running. After 2 minutes
a note explains that scanned pages need OCR, which is slow on a CPU.

-   **Docling** stops between page batches and keeps the pages it finished.
    The run is saved as **Partial**, with a note such as "Docling stopped at
    the 10-minute limit after 6 of 40 pages". Its output and boxes cover
    those pages only, and it gets no Compare badges.
-   **LiteParse** is stopped and the run is saved as **Timed out**.
-   For **LlamaParse** and **Azure**, ParseBench stops waiting and saves the
    run as **Timed out**. The job may still finish, and be billed, on the
    provider's side.

## Bounding boxes and compare mode

### Bounding-box viewer

After a run, open the **Bounding boxes** tab next to the parsed output.

-   Boxes are coloured by kind: titles, text, tables, figures, lists,
    headers/footers and other. The legend chips switch each kind on or
    off.
-   Switch between **blocks**, **lines** and **words** when the parser
    returns more than one level.
-   Hover a box to see its text. Click a box, or an entry in the list on
    the right, to highlight it.
-   **By type / Black** switches the box colours. **Black** draws thin
    black outlines with no fill and no labels, on screen and in downloads.
-   **Download** offers:
    -   **This page (PNG)**: the current page with the visible boxes;
    -   **All pages (ZIP)**: for every page, `page_0001.png` (clean) and
        `page_0001_bbox.png` (with boxes);
    -   **All pages (PDF)**: one PDF with the boxes drawn on every page.

    The all-pages downloads follow the current level and the box types
    shown, cover at most 100 pages, and appear wherever a saved run is
    shown (Benchmark, the run detail and the Compare cards).

| Parser     | Box levels           | Where the boxes come from                          |
|------------|----------------------|----------------------------------------------------|
| LiteParse  | block, line, word    | classified layout blocks, text items, word boxes   |
| Docling    | block                | each document item's provenance box                |
| LlamaParse | block                | expanded `items` (when the `fast` tier returns them) |
| Azure DI   | block, line, word    | paragraphs/tables/figures, lines, words            |

Boxes need page geometry, so they are shown for **PDFs and images** only.
DOCX, XLSX and PPTX files still parse to text. The backend renders up to
30 pages per document for the viewer.

LlamaParse stays on the `fast` tier. If that tier returns no item boxes,
the viewer says so; switching tier is a separate cost decision.

### Compare mode

Open **Compare** in the sidebar, choose a document and the parsers to
run, and click **Run comparison**.

-   **Cloud parsers** (LlamaParse, Azure) run in parallel and use API
    credits. Untick them to compare only the local parsers.
-   **Local parsers** (LiteParse, Docling) run one at a time so they don't
    compete for the same CPU. A local parser shows *Queued* while the
    other one runs, and its latency never includes that waiting time.
-   The **first run** of a local parser after starting the backend
    includes loading its models and is labelled *Includes model loading*.
    For Docling this can take minutes; later runs are much faster.
-   One page navigator moves every card. The comparison table and badges
    only count parsers that finished; a failed parser shows its error.
-   **Export comparison image** saves one PNG of the current page across
    all finished parsers.

API endpoints used by these views:

-   `POST /api/parse/{parser_id}` returns, in addition to the Markdown
    and timing, `boxes` (page fractions 0–1, origin top-left),
    `box_levels`, `boxes_note`, `table_count` and `cold_start`.
-   `POST /api/pages` renders a PDF's pages (or an image) to JPEG images
    for the viewer.

## Is the text right? Agreement, confidence and the recommendation

ParseBench has no answer key for your documents, so it cannot say which
parser read them correctly. It shows two signals instead, and a
recommendation built from them. None of this calls a parser again or
spends API credits: it reads the saved runs.

### Agreement between parsers

When two or more parsers have run on the same document, ParseBench
compares their text place by place on the page.

-   In **Compare** and **Saved comparison**, each card shows
    **Agreement 94%**: how much of this parser's text the other parsers
    also read, page by page. A parser that misses text the others found
    scores lower too.
-   Pick **Agreement** next to *By type / Black* to colour each block:
    **green** (the other parsers read the same text there), **amber**
    (partly the same), **red** (different text, a different number, or
    missing), **grey** (too little text to check). Click a block to see
    every parser's reading side by side, with differing numbers in bold.
-   Numbers are compared after removing formatting, so `$4,520.00` and
    `4520` count as the same number.

**Agreement is not accuracy.** Parsers can agree on the same wrong text.
Use the red areas as a list of places to check by eye. Runs saved before
this feature kept only 300 characters per block; run those parsers again
for a full comparison.

### Low-confidence words

Azure reports a confidence for every word, and LiteParse for every line
it reads with OCR. When a run has these, the viewer shows a **Low
confidence** button that outlines in red the words (or lines) under 80%
confidence and counts them. Docling and LlamaParse do not report
confidence.

### Recommendation and report

The document page has a **Recommendation** card, based on each parser's
latest successful run of that document:

-   Fewer than 2 successful runs: no verdict, run more parsers first.
-   Exactly 2: no winner, because with two parsers ParseBench cannot tell
    which one is right. It says whether they agree (90% or more) and, if
    they do, which is cheaper or faster.
-   3 or more: the parser with the best agreement wins. Among parsers
    within 3 points of the best, the cheaper one wins, then the faster.
    When the winner is a paid parser and a free one is within 5 points,
    the card names the free one as an alternative.

The reasons are plain sentences from the numbers: agreement, tables
found, time, cost, whether the PDF is scanned, and low-confidence words.
The card also shows the document type (digital, scanned or mixed, from
the PDF's text layer).

-   **Download report** saves a one-page PDF: the verdict and its reasons,
    every parser's numbers, and page 1 with the recommended parser's
    blocks coloured by agreement.
-   **Copy summary** copies the same as plain text, for chat or email.

**Costs are estimates.** `backend/costs.py` holds a list price per page
for each parser (local parsers are free), with where each number came
from. Edit it to match your own plan.

New API endpoints:

-   `GET /api/agreement?runs=12,13,14` compares 2–4 saved runs of one
    document.
-   `GET /api/documents/{id}/recommendation` returns the verdict, its
    reasons, the document type and one row per parser.
-   `GET /api/documents/{id}/report.pdf` returns the report.

## Runs history, documents and parsers

Every parse you run from **Benchmark** or **Compare** is saved on this
computer: successful, partial, failed and timed-out runs alike, with the Markdown,
bounding boxes, timing and a copy of the document. A request the backend
rejects before parsing (unsupported format, empty or too-large file) is
not saved. The same file uploaded twice is stored once.

-   **Runs history** lists every run, newest first. Search by file name,
    filter by parser or status, and sort by time, duration or boxes.
    Tick 2–4 runs of the same document and click **Compare selected** to
    see them side by side; nothing is re-run and no credits are spent.
    **Export CSV** downloads the runs that match the current filters.
    Open a run to see its metrics, output and boxes, copy or download the
    Markdown, **Run again** (loads the document and parser on Benchmark),
    **Open in Compare**, or delete it.
-   **Documents** shows each document that has been run, with a page-one
    thumbnail and the parsers that have run on it. Open a document to see
    how each parser did on its latest successful run, every run of it,
    and a saved comparison of the latest runs. Sample documents from
    `documents/` that you have not run yet are listed underneath.
    **Upload** loads a file into Benchmark; it joins the library once it
    is run.
-   **Parsers** shows whether each parser is ready (cloud parsers name
    the missing environment variables, never their values), its box
    levels, your run counts, its median time on warm runs and the batch
    benchmark median. The format table shows which parser accepts which
    file type and whether boxes are possible.

### Where the data lives

History is kept in `data/` at the repository root, which is git-ignored:

-   `data/parsebench.db`: the runs (SQLite);
-   `data/documents/`: one copy of each document you have run.

To clear it, delete runs or documents in the app (a document goes when
its last run is deleted), or stop the backend and delete the `data/`
folder. Set `PARSEBENCH_DATA_DIR` to keep history somewhere else; a
relative path is resolved from the repository root.

For screenshots or demos, keep a separate history so your own runs stay
out of it (`data-demo/` is git-ignored too):

``` bash
PARSEBENCH_DATA_DIR=data-demo .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

API endpoints used by these pages:

-   `GET /api/runs`: saved runs, with `q`, `parser`, `status`, `document`,
    `sort` (`created_at`, `latency`, `boxes`), `order`, `limit` and
    `offset`.
-   `GET /api/runs/export.csv`: the matching runs as CSV.
-   `GET /api/runs/{id}` and `DELETE /api/runs/{id}`: one run with its
    output and boxes.
-   `GET /api/documents` (`q`, `format`), `GET /api/documents/{id}` and
    `DELETE /api/documents/{id}`.
-   `GET /api/documents/{id}/file`, `/pages` and `/thumbnail`: the stored
    copy, its rendered pages and a page-one thumbnail.
-   `GET /api/samples` and `GET /api/samples/file?path=`: the documents in
    `documents/`.
-   `GET /api/parsers`: readiness, box levels, supported formats and run
    statistics per parser.
-   `GET /api/runs/{id}/annotated?format=zip|pdf&style=black|kind&level=…&hide=…`:
    the run's pages with its boxes drawn on them (at most 100 pages);
    `level` defaults to the run's coarsest and `hide` lists box types to
    leave out.
-   `POST /api/parse/{parser_id}` also returns `run_id` and `document_id`;
    a failed or timed-out parse returns `{"detail", "run_id"}`.

## Run the tests

From the repository root, with `.venv` activated:

``` bash
python -m unittest discover -s tests -t . -v
```

From `frontend/`:

``` bash
npm test          # box helpers, badges, compare scheduling, history helpers
npm run build     # type-check and build
npm run lint
```

The tests use fake parser responses, so they need no API keys and make
no cloud calls. The backend tests keep their history in a temporary
folder, never in `data/`.

## Benchmark methodology and metrics

ParseBench separates several evaluation dimensions because they measure
different things.

  -----------------------------------------------------------------------
  Metric                  What it indicates       What it does not prove
  ----------------------- ----------------------- -----------------------
  Processing latency      Time taken for a        That the output is
                          recorded parsing run    accurate

  Run availability /      Whether a parser        That the extracted
  success                 completed, failed, or   content is correct
                          was unsupported in the  
                          recorded benchmark      

  Field recovery          Whether expected fields That every value is
                          were found in a         exact or associated
                          targeted test           with the correct field

  Table preservation      Whether targeted        General table accuracy
                          outputs retained the    across all documents
                          required table          
                          structure               

  Qualitative output      Readability, ordering,  A standardized numeric
  review                  corruption, and visible accuracy score
                          structure issues        
  -----------------------------------------------------------------------

### Interpreting results responsibly

-   Individual timings captured from a single run are observations, not
    repeated-trial performance estimates.
-   Saved corpus-level results measure availability and latency unless a
    separate ground-truth scoring process was performed.
-   Targeted synthetic-invoice field and table checks are diagnostic
    tests; they should not be presented as overall parser accuracy.
-   Different sample sizes or denominators should be stated clearly and
    should not be treated as directly equivalent.
-   A value appearing in extracted text does not prove it was assigned
    to the correct row, column, transaction, or field.
-   Metrics that were not measured should be reported as unavailable,
    not estimated.

For a stronger future evaluation, use a fixed document set, verified
ground-truth annotations, consistent parser configurations, multiple
timing trials, explicit sample sizes, and separate scoring for field
values, table cells, reading order, and text error rates where a
reliable reference transcription exists.

## Project structure

The main areas of the repository are expected to include:

``` text
ParseBench/
├── backend/                 # FastAPI application and backend logic
│   ├── main.py              #   parse endpoint, parser registry, run saving
│   ├── history.py           #   SQLite run history and stored documents
│   ├── library_api.py       #   runs, documents, samples, agreement and report endpoints
│   ├── agreement.py         #   where parsers read the same text, and agreement scores
│   ├── recommend.py         #   the per-document parser recommendation
│   ├── report.py            #   the one-page PDF report
│   ├── doctype.py           #   digital, scanned or mixed PDF
│   ├── costs.py             #   estimated price per page (edit to match your plan)
│   └── samples.py           #   sample documents in documents/
├── frontend/                # React + TypeScript + Vite application
├── documents/               # Sample documents for testing parsers (git-ignored)
├── data/                    # Your run history and document copies (git-ignored)
├── parsers/                 # Parser-specific integration code, where applicable
├── results/                 # Saved benchmark CSV files
├── tests/                   # Backend unit tests (unittest)
├── docs/superpowers/        # Designs and implementation plans
├── requirements.txt         # Python dependencies
├── .env.example             # Safe template for environment variables
├── .gitignore
└── README.md
```

The exact files may evolve as the project changes. Use the repository
tree as the source of truth if a directory or file differs.

## Troubleshooting

### The frontend says "Failed to fetch"

1.  Confirm the backend is running.
2.  Open http://127.0.0.1:8000/api/health.
3.  Check the browser's Developer Tools → **Network** tab for the
    failing request and response.
4.  Check that FastAPI's CORS allowlist includes the frontend origin,
    including the port (for example, `http://localhost:5173` or
    `http://localhost:5174`).

### Port 5173 is already in use

Vite may choose another port. Open the URL shown in its terminal and
make sure the backend CORS configuration allows that origin.

### A parser fails or appears to hang

1.  Every parser stops at 10 minutes (see [Time limits](#time-limits)).
    A run that stops there is saved as **Timed out** or, for Docling,
    **Partial**.
2.  Check the backend terminal for the actual exception or subprocess
    output.
3.  Verify that the document is valid, supported, and below the upload
    limit.
4.  Confirm local parser packages and command-line tools are installed.
5.  For cloud parsers, verify credentials, endpoint, network access,
    quotas, service status, and billing configuration.
6.  Do not assume a generic frontend error proves that the uploaded
    document is corrupt; inspect the backend response and logs.

### Historical benchmark metrics fail to load

Confirm that the expected CSV files exist in `results/` and that the
backend can read them. Check the backend logs and browser Network tab
for the precise error.

## Security

-   **Never commit `.env` or real credentials.**
-   Commit `.env.example` only with placeholder values.
-   Do not put API keys in frontend code: frontend variables can be
    exposed to users.
-   Use least-privilege cloud credentials and follow your organization's
    approved secret-sharing process.
-   If a real key has been committed or exposed, revoke or rotate it;
    deleting it from the latest commit is not enough.
-   Treat uploaded documents and extracted text as potentially
    sensitive. Runs history keeps a copy of every document you run in
    `data/documents/`; delete documents you should not keep.
-   Check `git status` and staged files before committing:

``` bash
git status
git diff --cached
```

## Limitations and future improvements

Possible next steps include:

-   Add a verified AWS Textract integration if required.
-   Standardize the ground-truth test set and scoring procedure.
-   Add repeated latency trials and clearer reporting of sample sizes.
-   Expand field-level and table-cell evaluation.
-   Improve parser error reporting and progress feedback for
    long-running requests.
-   Document tested operating-system and dependency versions for
    reproducibility.

These are potential improvements, not claims that the features are
already implemented.
