# ParseBench: Bounding-box viewer, compare mode and benchmark charts

Date: 2026-12-07 · Repo: `D:\Learn-Parser` (GitHub: ParseBench) · Status: draft for approval

## 1. Intent

ParseBench is a local React + FastAPI app: upload one document, pick one of four
parsers (LiteParse, Docling, LlamaParse, Azure Document Intelligence), see the
Markdown output and latency. Separately, the author built a bounding-box task
during their internship (static black boxes drawn on page PNGs for Gemini,
LlamaParse and Textract).

This change brings bounding boxes into ParseBench and makes the app the
showcase of the internship work. It is shown to the internship supervisor
now, and screenshots of it go into a blog / LinkedIn post later. So the bar is:
**it must look polished and tell the benchmark story in one screen**, while
staying honest (no invented metrics; the app already says "Not measured" where
there is no data, and that stays).

## 2. Goals

1. **Box viewer (single parser).** After a parse, the "Document preview" tab
   (today a placeholder: "Preview is not rendered in this version") shows the
   document's pages with the parser's boxes drawn on top.
   - Boxes coloured by element kind (title, text, table, figure, list,
     header/footer, other), with a legend that doubles as on/off toggles.
   - Level switch when the parser offers more than one (block / line / word).
   - Hover a box → tooltip with its kind and text. Click a box → it stays
     highlighted and the matching entry in a side list scrolls into view;
     clicking a list entry highlights its box.
   - Page navigation (prev/next, "Page 2 of 7"), zoom (fit width / 100% / 150%).
   - "Download PNG" of the current page with boxes (drawn with the Canvas API).
2. **Compare mode.** A new "Compare" page (sidebar nav item) where one upload
   runs several parsers on the same file. **Cloud parsers run in parallel;
   local parsers (Docling, LiteParse) run one at a time** so they don't fight
   over the same CPU and inflate each other's latency (see 7.6).
   - Parser checkboxes, all four ticked by default. Cloud parsers carry a
     "uses credits" tag; the user can untick them.
   - Results grid (2×2 on desktop, stacked on mobile): one card per parser,
     with states queued → running → done / failed, then status, latency, box
     count, character count, and a compact box viewer. Cards fill in as each
     request finishes.
   - One page navigator drives all cards (same page side by side).
   - Comparison table under the grid: latency, boxes (per level), output
     characters, tables detected, status, with badges "Fastest",
     "Most detailed boxes", "Most text". A failed parser shows its error in its
     card and gets no badge; the others still render.
   - "Export comparison image": one PNG of the current page across all
     finished parsers, labelled with parser name and latency, for the blog
     post. Canvas API, no new dependency. Lowest priority in this list.
3. **Benchmark charts.** The "Historical benchmark comparison" section gets
   charts built with `recharts` (already in `package.json`, unused today):
   median vs P95 latency per parser, and field recovery % vs table
   preservation % per parser. Same data the cards show now
   (`/api/benchmark/summary`); the cards stay as the detail view.
4. **Visual polish.** Each parser keeps its existing identity colour
   (LiteParse `#34d399`, Docling `#60a5fa`, LlamaParse `#c084fc`, Azure
   `#fbbf24`) as the accent on its cards, chart series and badges. Box colours
   are by kind, not by parser, so the legend means the same thing everywhere.
5. **Two fixes the work passes through anyway.**
   - Azure currently calls `begin_analyze_document` **twice** when a document
     has tables (pays twice). Make one call with Markdown output and read both
     the Markdown and the layout from it.
   - LiteParse runs through the `lit` CLI and only returns Markdown. Switch the
     app to the Python `LiteParse` API (already used in
     `parsers/liteparse_runner.py`) so it returns Markdown and text items with
     coordinates in one run.

## 3. Non-goals

- Accuracy scoring of boxes (IoU vs ground truth). That lives in the separate
  `document-benchmark` project; not in this app.
- Saved run history, document library, settings page (stay placeholders).
- Adding Textract or Gemini to ParseBench.
- Office-to-PDF conversion. DOCX / XLSX / PPTX still parse to text, but the box
  view shows "Bounding boxes need a PDF or image" for them.
- Deployment, auth, multi-user.

## 4. Anti-goals (failure even if it works)

- Silently raising API spend: no automatic LlamaParse tier upgrade, no extra
  Azure calls, no auto-running cloud parsers without the visible checkboxes.
- Breaking the current single-parser flow or its Markdown / JSON / text /
  table output tabs, copy and export buttons.
- Invented or decorative numbers. Every metric shown comes from a real run or
  the existing CSVs; missing data says so.
- Demo content built on client documents. Sample/demo files are the synthetic
  invoice and arXiv PDFs already in `documents/`.

## 5. Constraints

- Backend runs in **WSL**, Python 3.10, venv at `.venv/` (Linux layout).
  `pypdfium2` and `Pillow` are already installed (Docling dependencies): use
  them for page rendering. **No new Python dependencies.**
- Frontend: React 19, Vite 8, Tailwind 4, `lucide-react`, `recharts`.
  **No new npm dependencies.**
- Upload limit stays 20 MB; CORS stays localhost:5173/5174, GET/POST.
- Secrets stay in `.env` (gitignored). Nothing secret in responses or logs.
- Existing endpoint `POST /api/parse/{parser_id}` keeps every field it returns
  today; new fields are additive.

## 6. Approaches considered

**Where boxes are drawn**
- A. Backend draws boxes into PNGs (like the internship zip). Simple, but
  static: no hover, toggles, level switch or click-to-highlight.
- **B. Backend returns page images + normalised boxes as JSON; the browser
  draws an SVG overlay. (Chosen.)** Interactive, resolution-independent, and
  the same data feeds the single viewer, compare cards and PNG export.
- C. Render PDFs in the browser with pdf.js. Needs a new dependency and buys
  nothing over B, since boxes are normalised anyway.

**How compare mode runs parsers**
- **A. Frontend fires the existing parse endpoint once per selected parser,
  concurrently. (Chosen.)** Cards fill in as each finishes; a slow or failing
  parser doesn't block the others; no new parse endpoint.
- B. One `/api/compare` endpoint that runs all and returns together. One long
  wait with no progress, and one failure complicates the whole response.

**Scope** — the author chose option B of three: (A) single viewer + charts;
**(B) A + compare mode** ; (C) B + saved run history.

## 7. Design

### 7.1 Normalised box format (backend → frontend)

Every parser's boxes are converted to one shape, coordinates as **fractions of
the page (0..1), origin top-left**:

```json
{
  "page": 1,
  "x0": 0.081, "y0": 0.112, "x1": 0.512, "y1": 0.139,
  "kind": "title",
  "level": "block",
  "text": "INVOICE #1042"
}
```

- `kind` ∈ `title | text | table | figure | list | header_footer | other`.
- `level` ∈ `block | line | word`.
- `text` truncated to 300 characters.
- Boxes with non-positive width/height after clamping to 0..1 are dropped.

`POST /api/parse/{parser_id}` gains (additive):

```json
"boxes": [ ...normalised boxes... ],
"box_levels": ["block", "line"],
"boxes_note": null
```

Also additive: `"table_count": 3` (or `null` when the parser can't say), taken
from each parser's structured output, not from Markdown: Azure `tables[]`,
Docling table items, LiteParse table blocks, LlamaParse table items (falling
back to counting Markdown pipe tables **and** HTML `<table>` blocks when there
are no items). `null` is shown as "Not available".

`boxes_note` is a human sentence when boxes are unavailable or partial (e.g.
"LlamaParse returned no item boxes at the 'fast' tier", "Office formats have no
page geometry"). Parsing still succeeds when boxes fail; the failure is a note,
not an error.

### 7.2 Per-parser mapping

| Parser | Source of boxes | Levels | Kind mapping | Units → 0..1 |
|---|---|---|---|---|
| LiteParse | Python API with `extract_blocks=True`: classified blocks (block), page `text_items` (line) and their `words` (word), all with `x, y, width, height` in top-left 72-DPI page space; page `width/height` | block, line, word | block type: heading→title, paragraph→text, list item→list, table→table, figure/image→figure, header/footer→header_footer, else other; lines and words → text | divide by page width/height |
| Docling | each document item's `prov[].bbox` + `page_no`; page size from `document.pages` | block | item label: title/section_header→title, text/paragraph→text, table→table, picture→figure, list_item→list, page_header/page_footer→header_footer, else other | convert to top-left origin with the page height, then divide |
| LlamaParse | parse with `expand=["markdown","items"]`; each page's items' `bbox` (x, y, w, h). Same extraction as `document-benchmark/benchmark/parsers/llamaparse.py` | block | item `type`: heading→title, text→text, table→table, image→figure, list→list, else other | page points; divide by page width/height from the response |
| Azure DI | one `prebuilt-layout` call with Markdown output: `paragraphs[].boundingRegions` (block), `pages[].lines` (line), `pages[].words` (word), `tables[].boundingRegions`, `figures[].boundingRegions` | block, line, word | paragraph `role`: title/sectionHeading→title, pageHeader/pageFooter/pageNumber→header_footer, none→text; tables→table; figures→figure | polygon → min/max x,y; divide by `page.width/height` (inches for PDF, pixels for images, same unit as the polygon) |

LlamaParse tier stays **`fast`** (current setting). If `fast` returns no item
boxes, return the Markdown with a `boxes_note` saying so; do not change tier.
The author decides on a tier change separately because it costs ~10× more.

Where each parser's coordinate origin or units turn out different from this
table, the builder verifies against a real response and fixes the mapping; the
contract is the normalised format above.

### 7.3 Page images endpoint

`POST /api/pages` — multipart `file`, same size limit and temp-file handling as
the parse endpoint.

```json
{
  "page_count": 7,
  "rendered_pages": 7,
  "pages": [ { "page": 1, "width_px": 1240, "height_px": 1754,
               "image": "data:image/jpeg;base64,..." } ],
  "note": null
}
```

- PDF: render with `pypdfium2`, scaled so the long side is ~1600 px, JPEG
  quality ~85.
- Images (PNG/JPG/TIFF/BMP/WEBP): open with Pillow, first frame, convert to
  RGB, same size cap.
- Cap **30 pages**; `note` says "Showing the first 30 of N pages" when capped.
  Boxes for later pages are ignored by the viewer.
- Office formats: 415 with "Bounding boxes need a PDF or image."

The frontend calls `/api/pages` once per uploaded file (single or compare
mode) and reuses the images for every parser.

### 7.4 Frontend structure

`App.tsx` is 683 lines; new UI goes in components:

- `components/BoxViewer.tsx` — page image + SVG overlay, legend toggles, level
  switch, hover tooltip, click highlight, side list, page nav, zoom, PNG
  download. `compact` prop for compare cards (no side list, smaller controls).
- `components/CompareView.tsx` — upload, parser checkboxes, concurrent runs,
  card grid, shared page navigator, comparison table with badges, export image.
- `components/BenchmarkCharts.tsx` — the two recharts charts.
- `lib/api.ts`, `lib/boxes.ts` (types, kind colours, badge logic) as needed.

Kind colours (fixed, used in legend, overlay and export):
title `#6366f1`, text `#0ea5e9`, table `#10b981`, figure `#f59e0b`,
list `#ec4899`, header_footer `#94a3b8`, other `#64748b`. Overlay boxes use a
2 px stroke with ~12% fill; highlighted box gets a thicker stroke and higher
fill.

Single-parser flow: after a successful parse, fetch `/api/pages` for the same
file (if PDF/image) and show `BoxViewer` in the "Document preview" tab. The
existing output tab is unchanged.

Badge rules: Fastest = lowest latency among successes; Most detailed boxes =
most boxes at the finest level each parser offers; Most text = most output
characters. Ties → all tied parsers get the badge. Fewer than two successes →
no badges.

### 7.5 Testing

- Backend: standard-library `unittest` tests (pytest isn't installed and no new
  dependencies are allowed; pytest can still run them later) for the four
  box-normalisation functions and the table counts, using small hand-written
  fixture objects shaped like each SDK's response (no API calls, no keys), plus
  `/api/pages` on a 2-page PDF generated with `reportlab` and a PNG, via
  FastAPI's `TestClient` (`httpx` is installed).
- Frontend: `npm run build` (tsc + vite) and `npm run lint` pass.
- Manual check with the synthetic invoice PDF and one arXiv PDF: all four
  parsers in compare mode; screenshots of single viewer, compare page and
  charts.

### 7.6 Running parsers and honest latency

Today `parse_document` is `async def` but calls the parser synchronously, so
uvicorn handles one parse at a time. Change:

- Run each parser call in a worker thread (`run_in_threadpool` /
  `asyncio.to_thread`) so cloud calls and `/api/pages` don't block each other.
- A process-wide lock per **local** parser (Docling, LiteParse) plus one shared
  "local CPU" lock, so at most one local parser runs at any moment. Latency is
  measured **inside** the lock, so each number covers only that parser's own
  work, not time spent waiting.
- The frontend sends local parser requests one after another (cards show
  "queued"), and cloud requests right away.
- Reuse loaded models: one `DocumentConverter` and one `LiteParse` instance
  per process, created lazily and kept. The response gains
  `"cold_start": true|false`; when true, the card and the single-run metrics
  show "includes model loading (first run)". No startup warm-up, so the
  backend starts as fast as it does today.
- Badges compare exactly what's on screen, cold starts included; a cold-start
  latency is marked on its card, so the reader sees why it's slower.

Keep the existing `parse_document(file_path)` signature in
`parsers/azure_parser.py` (used by `scripts/run_azure_full.py`); add the
layout-returning function alongside it.

### 7.7 Delivery

Work on branch `feature/bbox-compare` off `main`. Commits and any push happen
only when the author asks. README gets a short section on the box viewer and
compare mode.

## 8. Calls made after the design review (author to check)

1. Local parsers run one at a time in compare mode; cloud parsers in parallel.
2. Loaded models are reused across runs; first-run latency is labelled
   "includes model loading" instead of warming up at startup.
3. "Tables detected" comes from each parser's structured output; "Not
   available" when a parser can't say.
4. LiteParse gets block-level boxes with kinds via `extract_blocks=True`, if a
   real run confirms it leaves the Markdown and latency essentially unchanged;
   otherwise it stays line/word only.
5. Tests use standard-library `unittest`, so no new dependency.

## 9. Left to the builder

- Exact component split and state management (plain React state is fine).
- Exact render scale/quality within the stated size targets.
- Loading skeletons, empty states and animation details, within the existing
  Tailwind look.
- Whether word-level boxes are fetched always or only when the level switch
  asks for them, as long as a 30-page document stays responsive.
