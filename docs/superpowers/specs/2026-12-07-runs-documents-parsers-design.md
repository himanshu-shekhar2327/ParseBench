# Runs history, Documents and Parsers pages — design

Date: 2026-12-07
Status: approved by the author (2026-12-07), after the design-review questions below
Builds on: `feature/bbox-compare` (bounding-box viewer and compare mode)

## 1. Intent

ParseBench's sidebar has three placeholder pages: Runs history, Documents and
Parsers. Each shows "not implemented yet". The author wants them working.

The author said: **"save every run and also do sensible work from your side
including any want to implement interactive application."** Saving every run
is the author's requirement. After the design review the author also decided:
**keep a copy of every document that is run** (stored locally), and **take
screenshots from a separate demo history**. Everything else in this document
is my proposal, and the author can correct any of it.

Why it matters:

- Today a result disappears as soon as you parse another file or refresh.
- Cloud parsers cost credits on every run.
- With every run saved, you run once and can then reopen, compare and count
  results later without paying again.
- The saved runs give real numbers for the author's internship write-up (a
  blog and LinkedIn post planned for later).

## 2. Goals

1. **Save every parse automatically.** Runs started from Benchmark and from
   Compare are both saved, whether they succeed or fail. Each saved run keeps
   its Markdown, boxes and metrics, plus one copy of the document so it can be
   reopened or run again.
2. **Runs history.**
   - Browse, search, filter and sort saved runs.
   - Open a run to see its output, bounding boxes and metrics.
   - Compare 2–4 saved runs of the same document side by side, without
     re-running anything.
   - Run a document again, delete runs, and export the list as CSV.
3. **Documents.**
   - A library of every document that has been run, with thumbnails.
   - Open a document to see all its runs and how the parsers did on it.
   - Run it or compare it without uploading it again, download it, or delete
     it.
   - The sample files in `documents/` are listed so a demo needs no upload.
4. **Parsers.**
   - One card per parser covering:
     - what it is and whether it runs locally (free) or in the cloud (uses
       credits);
     - whether it is configured;
     - the formats it accepts and the box levels it returns;
     - its stats from saved runs and from the earlier batch benchmark.
   - An interactive format-support matrix.

## 3. Non-goals

- Accounts, multiple users and login. It stays a single local user.
- Hosting, cloud sync and sharing links.
- Editing results, annotations, tags or notes.
- A Markdown diff between two runs. This is a good follow-up but is out of
  scope here.
- URL routing and deep links.
- The Settings page, which stays a placeholder.
- Importing the batch benchmark CSVs (`results/`) into the new storage. They
  stay where they are and are shown read-only.

## 4. Anti-goals

Any of these makes the work a failure, even if everything else works.

- **Spending cloud credits without an explicit Run click.** There are no
  automatic re-runs and no background refreshes. "Run again" only loads the
  file and parser; the user still clicks Run.
- **Documents or results leaving the machine or entering git.** The storage
  folder is git-ignored.
- **Showing API keys.** "Configured" is a yes/no answer. It may name the
  missing variable, but it never shows a value.
- **Invented or misleading numbers.**
  - Stats come only from real saved runs.
  - First runs, which include model loading, are excluded from latency
    medians and labelled wherever they appear.
  - Box counts use the finest level, as on the existing cards.
- **Breaking existing flows.** The Benchmark run, Compare and the existing
  API response fields keep working; all API changes are additive.
- **Client documents in demos or screenshots.** The sample documents are the
  arXiv PDFs and the synthetic invoices only. Screenshots come from a
  separate demo history (see 7.1 and 7.7), so real work never appears in
  them.

## 5. Constraints

- **No new dependencies.**
  - Backend: Python standard library only (`sqlite3`, `gzip`, `hashlib`,
    `csv`).
  - Frontend: the existing React, Tailwind, lucide and recharts.
- **Environment and tests stay the same.**
  - Code runs in the WSL venv.
  - Backend tests use `unittest`.
  - Frontend tests use `node --test` on pure helper modules, since there is no
    React test setup.
- **Existing behaviour is unchanged:**
  - the 20 MB upload limit;
  - the local-parser lock;
  - latency measured inside the lock;
  - the `cold_start` meaning.
- **Work happens on a new branch,** `feature/runs-documents-parsers`, created
  from `feature/bbox-compare`. Nothing is pushed.

## 6. Approaches

1. **SQLite database in the backend, plus stored document copies. (Chosen.)**
   - How it works: the server saves every parse automatically. One copy of
     each document is kept on disk, named by its content hash so that
     uploading the same file twice stores it only once.
   - For: it survives restarts and works in any browser, it is queryable for
     filters and stats, it is in Python's standard library, and it is testable
     with `unittest`.
   - Against: more backend code, and document copies take disk space.
2. **Browser storage (IndexedDB).**
   - For: no backend changes at all.
   - Against:
     - history lives in one browser profile and is lost if site data is
       cleared;
     - stats across runs and parsers are awkward;
     - the Parsers page can't combine them with server data;
     - there is no test setup for it.
3. **One JSON file per run on disk.**
   - For: easy to read by eye.
   - Against: listing, filtering and computing stats means opening every
     file, and large box arrays bloat each file. It gets slow and messy as
     history grows.

The author delegated the choice ("do sensible work from your side"). I chose
approach 1 because it is the only one where saved runs, documents and parser
stats come from one place, need no new dependency, and can be tested like the
rest of the backend.

## 7. Design

### 7.1 Storage

- **Location.** All data lives in a `data/` folder at the repo root, added to
  `.gitignore`.
  - The environment variable `PARSEBENCH_DATA_DIR` overrides the location.
    Tests point it at a temporary folder.
  - **Demo history (author's decision).** For screenshots, the author starts
    the backend with `PARSEBENCH_DATA_DIR=data-demo`, giving a clean history
    that holds only sample files. A relative path is resolved from the repo
    root. `.gitignore` covers both `/data/` and `/data-demo/`.
  - `data/parsebench.db` is the SQLite database.
  - `data/documents/<sha256>.<ext>` holds one copy of each distinct document.
- **Documents.** Each document is identified by the SHA-256 of its bytes, so
  the same file is stored once however many times it is uploaded. Columns:
  - `id` (the hash);
  - `filename` (the most recent name it was uploaded under);
  - `extension`, `size_bytes`;
  - `page_count` (PDF: counted at save time; image: 1; other formats: null);
  - `created_at`, `last_run_at`.
- **Runs.** One row per parse, with these columns:
  - `id` (autoincrement), `document_id`, `filename` (the name used for this
    run), `parser_id`;
  - `created_at`, stored in UTC as ISO 8601;
  - `status`: `success`, `failed` or `timeout`;
  - `error` (the same text the API returned), `latency_seconds`,
    `cold_start`;
  - `output_characters`, `output_bytes`, `table_count`;
  - `box_count` and `box_level` (the finest level; same rule as the frontend's
    `finestCount`), `box_levels`, `boxes_note`.
- **Run outputs.** A separate table holds the gzip-compressed Markdown and
  boxes JSON, so that listing runs never loads large blobs.
- **When a run is saved.**
  - Saved: inside `/api/parse`, after the parser returns or fails (a 502
    parser error or a 504 timeout).
  - Not saved, because no run happened: an unknown parser (404), an
    unsupported format (415), an empty file (400) or a file that is too
    large (413).
- **New response fields.** The `/api/parse` response gains `run_id` and
  `document_id`, both additive.
  - If saving fails, the parse result is still returned with `run_id: null`,
    the error is logged, and the UI shows "Not saved".
  - A storage problem must never cost the user a result they may have paid
    for.
- **Concurrency.** Compare sends requests in parallel.
  - Writes are serialised with a module-level lock.
  - Each call opens its own connection.
  - The database uses WAL mode.

### 7.2 Sample documents

- `GET /api/samples` lists the files under `documents/`, a local folder that
  is git-ignored. Each entry has its relative path, name, extension and size,
  plus a category taken from `results/benchmark_manifest.csv` when the file is
  listed there.
- `GET /api/samples/file?path=…` returns the file's bytes.
  - The path must resolve inside `documents/`; anything else gets a 400.
  - The frontend turns the bytes into a `File` and loads it into Benchmark or
    Compare exactly as if it had been uploaded.
- A sample appears in the Documents library once it has been run, like any
  upload. Unrun samples are shown in a separate "Sample documents" section.

### 7.3 API (new endpoints; all JSON unless noted)

| Method and path | Returns |
|---|---|
| `GET /api/runs?q=&parser=&status=&document=&sort=&order=&limit=&offset=` | `{runs: [RunSummary], total}`. `q` matches the filename. `sort` is one of `created_at` (default, newest first), `latency`, `boxes`. `limit` defaults to 50, max 200. |
| `GET /api/runs/{id}` | A RunSummary plus the output, shaped like the existing `ParseResult` (with `output_markdown`, `boxes`, `box_levels`, `boxes_note`) so the existing components can show it. |
| `DELETE /api/runs/{id}` | 204. |
| `GET /api/runs/export.csv` (same filters as the list) | `text/csv` of the RunSummary columns, without Markdown or boxes. |
| `GET /api/documents?q=&format=` | `{documents: [DocumentSummary], total_bytes}`. A DocumentSummary adds `run_count`, `parser_ids` (the distinct parsers run on it) and `last_run_at`. |
| `GET /api/documents/{id}` | The document plus all its RunSummaries, newest first. |
| `GET /api/documents/{id}/file` | The original bytes, with `Content-Disposition` set to the filename. |
| `GET /api/documents/{id}/pages` | The same response as `POST /api/pages`, rendered from the stored copy. |
| `GET /api/documents/{id}/thumbnail` | A `image/jpeg` of page 1, long side about 320 px. 415 for formats that can't be rendered to pages. |
| `DELETE /api/documents/{id}` | 204. Deletes the stored file and all its runs. |
| `GET /api/samples`, `GET /api/samples/file?path=` | See 7.2. |
| `GET /api/parsers` (existing, extended) | Each parser gains three fields. `configured` (bool): LiteParse and Docling when importable; LlamaParse when `LLAMA_CLOUD_API_KEY` is set; Azure when both Azure variables are set. `missing_env` (a list of variable names, never values). `box_levels`: LiteParse block/line/word; Docling block; LlamaParse block; Azure block/line/word. It also gains `stats` from saved runs: `runs`, `successes`, `failures`, `median_warm_latency_seconds` (successful runs that are not first runs only; null when there are none), `last_run_at`. |

A RunSummary has these fields:

- `id`, `created_at`, `document_id`, `filename`, `extension`;
- `parser_id`, `parser_name`;
- `status`, `error`, `latency_seconds`, `cold_start`;
- `output_characters`, `table_count`, `box_count`, `box_level`.

### 7.4 Runs history page

```
Runs history                                            [Export CSV]
[Search document…]  [Parser ▾]  [Status ▾]                 42 runs
┌───┬───────────────┬───────────────────────┬───────────┬────────┬──────────┬──────────┬────────┐
│ ☐ │ When ▾        │ Document              │ Parser    │ Status │ Time     │ Boxes    │ Tables │
│ ☐ │ Today 10:42   │ synthetic_invoice.pdf │ LiteParse │ ✓      │ 0.38 s   │ 34 words │ 0      │
│ ☐ │ Today 10:40   │ synthetic_invoice.pdf │ Docling   │ ✓      │ 96.9 s ◷ │ 3 blocks │ 0      │
│ ☐ │ Today 10:31   │ 2610.28311.pdf        │ Azure DI  │ ✕      │ —        │ —        │ —      │
└───┴───────────────┴───────────────────────┴───────────┴────────┴──────────┴──────────┴────────┘
2 selected · same document   [Compare selected]  [Delete]                 [Load more]
◷ = first run, includes model loading
```

- **Filters and sorting.** Filters and search update the list as you type,
  with a short debounce. Clicking the When, Time or Boxes header sorts by
  that column. "Load more" pages through the list 50 runs at a time.
- **Opening a run.** Clicking a row opens the run detail:
  - a header with the document, parser, when it ran and its status;
  - the same metric cards as the Benchmark page;
  - "Parsed output" and "Bounding boxes" tabs, using the existing viewer
    with page images from `/api/documents/{id}/pages`;
  - a failed run shows its error instead;
  - actions: Copy Markdown, Download Markdown, **Run again** (opens Benchmark
    with this file and parser loaded; the user clicks Run), **Open in
    Compare**, and Delete with a confirmation.
- **Compare selected.** This is enabled when 2–4 runs of the same document
  are selected; otherwise a hint says why it is disabled. It opens a saved
  comparison that looks like the Compare page (cards, badges, shared page
  navigator, comparison table, PNG export) and is filled from the saved runs.
  - Nothing is re-run and no credits are spent.
  - The Compare page's cards and comparison table are extracted into a shared
    component, used by live Compare and by the saved comparison.
- **Empty state.** "No runs yet. Run a parser on the Benchmark page and it
  will appear here." with a button that goes there.

### 7.5 Documents page

```
Documents                                      12 documents · 48 MB stored   [Upload]
[Search…]  [Format ▾]
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ ▓▓ page-1 thumb ▓│ │ ▓▓ page-1 thumb ▓│ │      DOCX        │
│ synthetic_inv…pdf│ │ 2610.28311.pdf   │ │ synthetic_inv…   │
│ PDF · 1 page     │ │ PDF · 14 pages   │ │ DOCX · 9 KB      │
│ 4 runs  ● ● ● ○  │ │ 1 run   ● ○ ○ ○  │ │ 2 runs  ● ● ○ ○  │
│ [Run] [Compare] ⋯│ │ [Run] [Compare] ⋯│ │ [Run] [Compare] ⋯│
└──────────────────┘ └──────────────────┘ └──────────────────┘

Sample documents (in documents/, not run yet)
  synthetic_invoice.png   PNG · 41 KB    invoice_image     [Run] [Compare]
  2610.28294.pdf          PDF · 855 KB   research_pdf      [Run] [Compare]
```

- **Cards.** The dots show which of the four parsers have been run on the
  document, in parser colours, with a tooltip naming them. Formats that can't
  be rendered to pages show a format tile instead of a thumbnail.
- **Card actions.**
  - **Run** opens Benchmark with the file loaded.
  - **Compare** opens Compare with the file loaded.
  - The ⋯ menu offers Download original and Delete.
  - Delete asks for confirmation and says how many runs will go with the
    document.
- **Opening a document.** Clicking a card opens the document detail:
  - a header with the thumbnail and file facts;
  - a "How the parsers did" table showing each parser's latest successful
    run: time (with the first-run mark), boxes, tables, characters and the
    number of runs;
  - every run of the document, each opening the run detail;
  - a button that opens the saved comparison of the latest run per parser,
    when there are at least two.
- **Upload.** Upload loads the file into Benchmark. A document only enters
  the library when it is run, so the library never holds files that have no
  results.

### 7.6 Parsers page

```
Parsers
┌──────────────────────────────────┐ ┌──────────────────────────────────┐
│ ● LiteParse          Local · Free│ │ ● Azure Document Intelligence    │
│ ✓ Ready                          │ │   Cloud · Uses credits           │
│ Boxes: blocks · lines · words    │ │ ✕ Not configured: set            │
│ Your runs: 18 · 18 ok · 0 failed │ │   AZURE_DOCUMENT_INTELLIGENCE_KEY│
│ Median (warm): 0.41 s            │ │ …                                │
│ Batch benchmark: 2.1 s · 32 docs │ │                                  │
│ [Try it on Benchmark]            │ │                                  │
└──────────────────────────────────┘ └──────────────────────────────────┘

Format support                  LiteParse  Docling  LlamaParse  Azure DI
.pdf   (boxes ✓)                   ✓          ✓         ✓          ✓
.docx  (no boxes)                  ✓          ✓         ✓          —
.png   (boxes ✓)                   ✓          ✓         ✓          ✓
…
```

- **Cards.** The batch-benchmark line comes from the existing
  `/api/benchmark/summary`; nothing new is computed for it. **Try it on
  Benchmark** opens Benchmark with that parser selected.
- **Format matrix.** Hovering or clicking a row highlights the parsers that
  accept that format, and the format's note says whether bounding boxes are
  possible. Clicking a parser column highlights its formats.

### 7.7 Changes to existing pages

- **App-level navigation.** App gets two actions:
  - `openInBenchmark(file, parserId?)`;
  - `openInCompare(file, parserIds?)`.

  Compare accepts an initial parser selection.
- **"Saved" confirmation.** After a Benchmark or Compare run, the result
  shows "Saved to history" with a "View" link, or "Not saved" when `run_id`
  is null.
- **Compare default selection (my call).** Compare starts with only the local
  parsers (LiteParse and Docling) ticked; the cloud ones must be ticked by
  hand.
  - Reason: the author flagged credit spending, and today all four are ticked
    by default.
  - Cost if wrong: one extra click to include cloud parsers.
- **Placeholders.** The placeholder texts for the three pages are removed.
  Settings keeps its placeholder.
- **README.** It gains a section on:
  - history, documents and parsers;
  - where data is stored, and how to clear it (delete `data/`);
  - **how to run a separate demo history for screenshots**, with the exact
    `PARSEBENCH_DATA_DIR=data-demo` start command.

### 7.8 Testing

**Backend (`unittest`, temporary data folder, fake parsers as in
`tests/test_api.py`):**

- Saving:
  - saved on success, on a parser error (502) and on a timeout (504);
  - not saved on 404, 415, 400 or 413;
  - the same bytes under two names give one document and two runs;
  - when saving fails, the parse still returns with `run_id: null`.
- Listing runs: filter by parser, status, document and `q`; sort by each key;
  pagination and `total`.
- Run detail: the Markdown and boxes come back exactly as saved.
- Deleting:
  - deleting a run;
  - deleting a document removes its runs and the stored file.
- Stored documents: the file download returns the same bytes; pages and the
  thumbnail work for a PDF; the thumbnail gives 415 for DOCX.
- Samples: listing works, and path traversal (`../.env`) is rejected.
- Parsers:
  - `configured` and `missing_env` follow the environment (patched in the
    test), and no value is ever present in the response;
  - stats exclude first runs from the median.
- CSV export: header and rows.

**Frontend (`node --test` on pure helpers):**

- run-list query building;
- the "compare selected" rule: 2–4 runs of the same document, and the reason
  shown when the button is disabled;
- relative time labels ("Today 10:42");
- the "how the parsers did" picking rule (the latest successful run per
  parser);
- the format-matrix data.

**Real checks:**

- Run LiteParse and Docling through the UI endpoints, restart the server, and
  confirm the history is still there.
- Reopen a run, confirm its boxes, and delete it.
- Cloud parsers are not run without the author's OK.

### 7.9 Calls made after the design review (mine, correctable)

- **CORS.** CORS gains `DELETE`, which today allows only `GET` and `POST`.
- **Route order.** `/api/runs/export.csv` is declared before
  `/api/runs/{id}`, so the second route doesn't capture it.
- **Failed runs report their `run_id`.** A failed parse (502 or 504) keeps
  its `detail` string and adds `run_id`, so the UI can show "Saved" next to
  the error. The body becomes `{"detail": "...", "run_id": 12}`. This is
  additive, and the existing `postFile` still reads `detail`.
- **Saved comparisons are keyed by run, not by parser.** Two runs from the
  same parser, such as a first run and a later one, can be compared, and
  each card shows its run time.
- **Deleting the last run deletes the document too.** The stored file goes
  with it, which keeps the library to "documents that have results".

## 8. Left to the builder

- Exact SQL schema, indexes and WAL setup.
- How components are split, and styling consistent with the existing pages.
- Thumbnail size and quality.
- Debounce timing.
- Wording of empty states.

## 9. Follow-up ideas (not in this work)

- A Markdown diff between two saved runs.
- Deep links to a run or document.
- A latency trend chart per document and parser.
- Tags and notes on runs.

## 10. Addendum: bounding-box downloads (approved 2026-12-07)

**Intent.** The author's earlier internship deliverable was one folder per
document and parser. It held two PNGs per page:

- `page_0001.png`, the clean page;
- `page_0001_bbox.png`, the same page with thin black box outlines, no fill
  and no labels.

The author wants app users to see their page output in that style and
download it.

**Approaches.**

- **Server-side drawing on saved runs (chosen).** Every run is now saved with
  its document (sections 7.1–7.3), so the backend can draw on the pages with
  Pillow and package them with Python's `zipfile`. Both are already
  available.
- **Browser-side (rejected).** It works for one page, which the app already
  does, but a multi-page ZIP or PDF would need a new library.

**Design.**

- **Box colour switch** in the box viewer: "By type" (as today) or "Black".
  "Black" draws thin black outlines with no fill and no labels, both on
  screen and in downloads.
- **Download menu** in the viewer:
  - This page (PNG). The existing download, now following the chosen style.
  - All pages (ZIP). For every page, `page_0001.png` and
    `page_0001_bbox.png`, the same naming as the author's deliverable.
  - All pages (PDF). One PDF with boxes drawn on every page.
- **Downloads follow the viewer's selection:** the current level (blocks,
  lines or words) and the box types shown.
- **Where the all-pages downloads appear:** wherever a saved run is shown,
  meaning the Benchmark result, the run detail and the Compare cards. They
  use `run_id`.
- **Endpoint:**
  `GET /api/runs/{id}/annotated?format=zip|pdf&style=black|kind&level=…&hide=…`.
  - At most 100 pages are included. The viewer says so when a document has
    more.
  - The file is named `<document stem>-<parser id>-bbox.zip` (or `.pdf`).
- **Errors:**
  - an unknown run, or a missing stored copy, gives 404;
  - formats that can't be rendered to pages give 415;
  - a bad `format`, `style` or `level` gives 400.

**Anti-goal.** Client documents are never used in demos or tests of this
feature.
