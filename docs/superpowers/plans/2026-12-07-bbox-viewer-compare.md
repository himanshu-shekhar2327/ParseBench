# Bounding-box viewer, compare mode and benchmark charts — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ParseBench shows each parser's bounding boxes on the document's pages, compares all four parsers side by side on one file, and charts the saved benchmark results.

**Architecture:** The backend converts each parser's native layout output into one normalised box format (fractions of the page, top-left origin) and adds it to the existing parse response; a new `/api/pages` endpoint renders page images once per file. The React frontend draws boxes as an SVG overlay on those images (single viewer and compact compare cards), schedules compare runs (cloud parallel, local one at a time), and exports PNGs with the Canvas API.

**Tech Stack:** FastAPI, pypdfium2, Pillow, liteparse 2.16, docling 2.141 / docling_core 2.103, llama_cloud 2.18, azure-ai-documentintelligence 1.0.2; React 19, Vite 8, Tailwind 4, lucide-react, recharts; stdlib `unittest`, Node 22 `node --test` (native TypeScript).

**Spec:** `docs/superpowers/specs/2026-12-07-bbox-viewer-compare-design.md` — read it before starting any task.

## Global Constraints

- Repo `D:\Learn-Parser` = `/mnt/d/Learn-Parser` in WSL `Ubuntu-22.04`. All commands run in WSL. Python is `.venv/bin/python` (3.10.12); Node via nvm (`source ~/.nvm/nvm.sh`), v22.
- **No new Python dependencies. No new npm dependencies.**
- Work on branch `feature/bbox-compare` off `main`. Commit only if the author has said yes to commits; **never push**.
- `POST /api/parse/{parser_id}` keeps every field it returns today; new fields are additive.
- Normalised box: `{"page": int, "x0": float, "y0": float, "x1": float, "y1": float, "kind": str, "level": str, "text": str}`, coordinates 0..1, origin top-left; `kind` ∈ `title | text | table | figure | list | header_footer | other`; `level` ∈ `block | line | word`; `text` ≤ 300 chars; boxes with non-positive width/height after clamping are dropped.
- Kind colours: title `#6366f1`, text `#0ea5e9`, table `#10b981`, figure `#f59e0b`, list `#ec4899`, header_footer `#94a3b8`, other `#64748b`.
- Parser identity colours: LiteParse `#34d399`, Docling `#60a5fa`, LlamaParse `#c084fc`, Azure `#fbbf24`.
- LlamaParse tier stays `"fast"`. Azure makes exactly **one** `begin_analyze_document` call per document.
- Page images: cap 30 pages, long side ~1600 px, JPEG quality ~85. Office formats → "Bounding boxes need a PDF or image."
- Upload limit 20 MB; CORS origins/methods unchanged. No secrets in responses or logs.
- No invented metrics: a missing value shows "Not available" / "Not measured".
- Demo and manual checks use only `documents/digital_pdf/synthetic_invoice.pdf`, `documents/images/synthetic_invoice.png` and the arXiv PDFs in `documents/digital_pdf/`. Cloud parser runs cost credits on the author's office keys: ask before running them.

**Commands**
- Backend tests: `wsl.exe -e bash -lc 'cd /mnt/d/Learn-Parser && .venv/bin/python -m unittest discover -s tests -t . -v'`
- Frontend checks: `wsl.exe -e bash -lc 'source ~/.nvm/nvm.sh && cd /mnt/d/Learn-Parser/frontend && node --test tests/ && npm run build && npm run lint'`
- Run app: backend `.venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000` (repo root); frontend `npm run dev` (in `frontend/`).

## Review Focus

1. **Pages of different sizes in one PDF (A4 + Letter, a landscape page):** each page's boxes line up with that page, because every mapper normalises by that page's own size. → Tasks 1 and 2 test a two-page fixture with different sizes.
2. **One parser fails in compare (missing key, 502, unsupported format):** its card shows the error, it gets no badge, the other parsers still finish and get badges. → Task 5 tests `runCompare` continuing after a rejection and `computeBadges` ignoring failures.
3. **A parser returns no boxes (LlamaParse `fast` with no items, DOCX input):** the viewer shows `boxes_note` instead of a blank page or crash. → Task 3 tests the API returning `boxes: []` with a note for `.docx`; Task 2 tests the LlamaParse note.
4. **A document longer than 30 pages:** only 30 pages render, the note says "Showing the first 30 of N pages", boxes for later pages are ignored. → Task 3 tests the cap with `max_pages=2` on a 3-page PDF.
5. **The user picks a new file while a compare run is still going:** results from the old file never appear on the new file's cards. → Task 5 tests `runCompare` with `isCancelled`.

---

### Task 1: Box format core + LiteParse and Docling mappers

**Files:**
- Create: `backend/boxes.py`
- Create: `tests/__init__.py` (empty), `tests/test_boxes.py`

**Interfaces:**
- Produces (all in `backend/boxes.py`):
  - `KINDS: tuple[str, ...]`, `LEVELS: tuple[str, ...] = ("block", "line", "word")`
  - `make_box(page: int, x0: float, y0: float, x1: float, y1: float, page_width: float, page_height: float, kind: str, level: str, text: str | None) -> dict | None` — inputs are absolute top-left coords in the page's own unit; returns the normalised box or `None`.
  - `levels_of(boxes: list[dict]) -> list[str]` — present levels in `LEVELS` order.
  - `count_markdown_tables(markdown: str) -> int` — pipe-table blocks (≥1 data row plus a `---` separator row) plus `<table` occurrences, case-insensitive.
  - `boxes_from_liteparse(result) -> list[dict]` and `liteparse_table_count(result) -> int | None`
  - `boxes_from_docling(document) -> list[dict]` and `docling_table_count(document) -> int`

- [ ] **Step 1: Create the branch**

Run: `wsl.exe -e bash -lc 'cd /mnt/d/Learn-Parser && git switch -c feature/bbox-compare && git branch --show-current'`
Expected: `feature/bbox-compare`

- [ ] **Step 2: Write the failing tests** (`tests/test_boxes.py`, fixtures built with `types.SimpleNamespace`)

```python
class MakeBoxTests(unittest.TestCase):
    def test_normalises_and_rounds(self):
        b = make_box(1, 61.2, 79.2, 306, 158.4, 612, 792, "text", "line", "Hello")
        self.assertEqual((b["x0"], b["y0"], b["x1"], b["y1"]), (0.1, 0.1, 0.5, 0.2))
        self.assertEqual((b["page"], b["kind"], b["level"], b["text"]), (1, "text", "line", "Hello"))
    def test_clamps_to_page(self):
        b = make_box(1, -10, -10, 700, 900, 612, 792, "text", "block", "x")
        self.assertEqual((b["x0"], b["y0"], b["x1"], b["y1"]), (0.0, 0.0, 1.0, 1.0))
    def test_drops_zero_area_and_bad_page_size(self):
        self.assertIsNone(make_box(1, 10, 10, 10, 50, 612, 792, "text", "line", "x"))
        self.assertIsNone(make_box(1, 0, 0, 5, 5, 0, 792, "text", "line", "x"))
    def test_truncates_text_and_handles_none(self):
        self.assertEqual(len(make_box(1, 0, 0, 5, 5, 10, 10, "text", "line", "a" * 500)["text"]), 300)
        self.assertEqual(make_box(1, 0, 0, 5, 5, 10, 10, "figure", "block", None)["text"], "")

class HelperTests(unittest.TestCase):
    def test_levels_of_orders_block_line_word(self):
        boxes = [{"level": "word"}, {"level": "block"}, {"level": "word"}]
        self.assertEqual(levels_of(boxes), ["block", "word"])
    def test_count_markdown_tables_pipe_and_html(self):
        md = "| a | b |\n|---|---|\n| 1 | 2 |\n\ntext\n\n<TABLE><tr><td>x</td></tr></table>"
        self.assertEqual(count_markdown_tables(md), 2)
        self.assertEqual(count_markdown_tables("| not a table |"), 0)

class LiteParseTests(unittest.TestCase):
    # page 1: 612x792, page 2: 842x595 (landscape) — Review Focus 1
    def test_blocks_lines_words_per_page_size(self): ...
    def test_kind_mapping(self): ...
    def test_table_count(self): ...

class DoclingTests(unittest.TestCase):
    def test_bottom_left_origin_converted(self): ...
    def test_two_pages_different_sizes(self): ...
    def test_label_mapping_and_table_count(self): ...
```

Assertions the `...` tests must make:
- LiteParse fixture: `result.pages = [page(page_num=1, width=612, height=792, blocks=[block(kind="heading", text="INVOICE", bbox=rect(61.2, 79.2, 244.8, 79.2))], text_items=[item(text="INVOICE", x=61.2, y=79.2, width=244.8, height=39.6, words=[word("INVOICE", 61.2, 79.2, 122.4, 39.6)])]), page(page_num=2, width=842, height=595, blocks=None, text_items=[item(text="Total", x=84.2, y=59.5, width=421, height=59.5, words=[])])]`. Expect: a `block`/`title` box `(0.1, 0.1, 0.5, 0.2)` text `"INVOICE"` on page 1; a `line`/`text` box `(0.1, 0.1, 0.5, 0.2)` on page 1; a `word`/`text` box `(0.1, 0.1, 0.3, 0.15)`; on page 2 a `line` box `(0.1, 0.1, 0.6, 0.2)`. `rect` has `x, y, width, height`.
- LiteParse kind mapping: `heading→title, paragraph→text, list_item→list, table→table, figure→figure, code→text, grid_fallback→other`; `rule` blocks produce **no** box; a block with `bbox=None` produces no box. Block text: `block.text`, else `"\n".join(block.lines)`, else `""`.
- `liteparse_table_count`: number of `kind == "table"` blocks across pages; `None` when every page has `blocks is None`.
- Docling fixture: `document.pages = {1: ns(size=ns(width=612, height=792)), 2: ns(size=ns(width=842, height=595))}`; `document.iterate_items()` yields `(item, level)`; `item.label` is a string or an object with `.value`; `item.prov = [ns(page_no=1, bbox=ns(l=61.2, t=712.8, r=306, b=633.6, coord_origin="BOTTOMLEFT"))]` → box `(0.1, 0.1, 0.5, 0.2)`. Same numbers with `coord_origin="TOPLEFT"` and `t=79.2, b=158.4` → same box. `coord_origin` may also be an enum with `.value`.
- Docling label mapping: `title, section_header → title`; `text, paragraph, caption, footnote → text`; `table → table`; `picture → figure`; `list_item → list`; `page_header, page_footer → header_footer`; anything else → `other`. All Docling boxes are `level="block"`. Text = `item.text` if present, else `""`. An item with several `prov` entries yields one box per entry.
- `docling_table_count(document) == len(document.tables)`.

- [ ] **Step 3: Run tests to verify they fail**

Run: backend tests command. Expected: FAIL / ERROR with `ModuleNotFoundError: No module named 'backend.boxes'`.

- [ ] **Step 4: Implement `backend/boxes.py`** with the signatures above. Read SDK objects with `getattr(obj, name, None)` only (no SDK imports), so plain fixtures and real SDK objects both work. Round normalised coords to 4 decimals.

- [ ] **Step 5: Run tests to verify they pass**

Run: backend tests command. Expected: all `test_boxes` tests PASS.

- [ ] **Step 6: Commit** (if the author allowed commits)

```bash
git add backend/boxes.py tests/__init__.py tests/test_boxes.py
git commit -m "feat(backend): normalised box format with LiteParse and Docling mappers"
```

---

### Task 2: LlamaParse and Azure mappers, single Azure call

**Files:**
- Modify: `backend/boxes.py`
- Modify: `parsers/azure_parser.py`
- Test: `tests/test_boxes.py`

**Interfaces:**
- Consumes: `make_box`, `count_markdown_tables` (Task 1).
- Produces:
  - `boxes_from_llamaparse(result) -> list[dict]` and `llamaparse_table_count(result, markdown: str) -> int`
  - `boxes_from_azure(result) -> list[dict]` and `azure_table_count(result) -> int`
  - `parsers/azure_parser.py`: `analyze_layout(file_path: str | Path) -> AnalyzeResult` (one call, `prebuilt-layout`, `output_content_format=DocumentContentFormat.MARKDOWN`); `parse_document(file_path) -> str` keeps its signature and returns `analyze_layout(file_path).content or ""`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_boxes.py`)

```python
class LlamaParseTests(unittest.TestCase):
    def test_items_to_blocks_per_page_size(self): ...
    def test_failed_pages_and_missing_bbox_skipped(self): ...
    def test_table_count_items_then_markdown_fallback(self): ...

class AzureTests(unittest.TestCase):
    def test_paragraph_roles_lines_words(self): ...
    def test_pixel_unit_image_page(self): ...
    def test_tables_and_figures(self): ...
```

Assertions:
- LlamaParse fixture: `result.items.pages = [ns(page_number=1, page_width=612, page_height=792, items=[ns(type="heading", value="INVOICE", md="# INVOICE", bbox=[ns(x=61.2, y=79.2, w=244.8, h=79.2)])]), ns(page_number=2, page_width=842, page_height=595, items=[ns(type="table", value=None, md="|a|", bbox=[ns(x=84.2, y=59.5, w=421, h=59.5), ns(x=84.2, y=178.5, w=421, h=59.5)])])]`. Expect page-1 `title` box `(0.1, 0.1, 0.5, 0.2)` text `"INVOICE"`; two page-2 `table` boxes, first `(0.1, 0.1, 0.6, 0.2)`. All `level="block"`. Text = `value`, else `md`, else `""`.
- LlamaParse type mapping: `heading→title, text→text, table→table, image→figure, list→list, header, footer→header_footer, code, link→other`.
- A page without `items` (failed page) and an item with `bbox=None` produce no boxes and no error; `result.items is None` → `[]`.
- `llamaparse_table_count`: count of `type == "table"` items when any page has items; otherwise `count_markdown_tables(markdown)`.
- Azure fixture: `result.pages = [ns(page_number=1, width=8.5, height=11, unit="inch", lines=[ns(content="INVOICE", polygon=[0.85, 1.1, 4.25, 1.1, 4.25, 2.2, 0.85, 2.2])], words=[ns(content="INVOICE", polygon=[0.85, 1.1, 2.55, 1.1, 2.55, 1.65, 0.85, 1.65])])]`, `result.paragraphs = [ns(role="title", content="INVOICE", bounding_regions=[ns(page_number=1, polygon=<same as line>)]), ns(role=None, content="Bill to", bounding_regions=[...]), ns(role="pageFooter", content="1", bounding_regions=[...])]`. Expect `block/title (0.1, 0.1, 0.5, 0.2)`, `line/text (0.1, 0.1, 0.5, 0.2)`, `word/text (0.1, 0.1, 0.3, 0.15)`, a `block/text` and a `block/header_footer` box.
- Azure role mapping: `title, sectionHeading → title`; `pageHeader, pageFooter, pageNumber → header_footer`; `footnote → other`; `None → text`.
- Pixel unit: page `width=1000, height=2000, unit="pixel"`, line polygon `[100, 200, 500, 200, 500, 400, 100, 400]` → `(0.1, 0.1, 0.5, 0.2)`.
- Tables: `ns(row_count=3, column_count=2, bounding_regions=[ns(page_number=1, polygon=...)])` → `block/table` box with text `"Table 3×2"`; figures → `block/figure` with text from `caption.content` when present, else `""`. `azure_table_count(result) == len(result.tables or [])`. Missing `paragraphs`/`tables`/`figures` (None) → no error.

- [ ] **Step 2: Run tests to verify they fail**

Run: backend tests command. Expected: ERROR `ImportError: cannot import name 'boxes_from_llamaparse'`.

- [ ] **Step 3: Implement the four functions in `backend/boxes.py`**, and `analyze_layout` in `parsers/azure_parser.py` (remove the second "if result.tables" call). A polygon becomes `min/max` of its x values (even indexes) and y values (odd indexes).

- [ ] **Step 4: Run tests to verify they pass**

Run: backend tests command. Expected: all PASS.

- [ ] **Step 5: Commit** (if allowed)

```bash
git add backend/boxes.py parsers/azure_parser.py tests/test_boxes.py
git commit -m "feat(backend): LlamaParse and Azure box mappers; Azure analyzes once"
```

---

### Task 3: Page images endpoint and box fields on the parse endpoint

**Files:**
- Create: `backend/pages.py`
- Create: `backend/parser_runs.py`
- Modify: `backend/main.py` (move `parse_with_*` out; shared upload helper; `/api/pages`; additive fields; threadpool + lock)
- Create: `tests/test_pages.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: all mappers and table counters (Tasks 1–2), `analyze_layout` (Task 2).
- Produces:
  - `backend/pages.py`: `PAGEABLE_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}`; `class UnsupportedPagesFormat(ValueError)`; `render_pages(path: Path, max_pages: int = 30, long_side_px: int = 1600, jpeg_quality: int = 85) -> dict` returning `{"page_count", "rendered_pages", "pages": [{"page", "width_px", "height_px", "image"}], "note"}`; `image` is a `data:image/jpeg;base64,…` URL; `note` is `f"Showing the first {max_pages} of {page_count} pages."` when capped, else `None`.
  - `backend/parser_runs.py`: `LOCAL_PARSERS = {"liteparse", "docling"}`; `LOCAL_PARSER_LOCK: threading.Lock`; `ParseOutput` TypedDict `{markdown: str, boxes: list[dict], table_count: int | None, boxes_note: str | None, cold_start: bool}`; `PARSER_FUNCTIONS: dict[str, Callable[[Path], ParseOutput]]`; `run_parser(parser_id: str, path: Path) -> tuple[ParseOutput, float]` — holds `LOCAL_PARSER_LOCK` for local parsers and measures latency **inside** the lock.
  - `POST /api/parse/{parser_id}` response adds `boxes`, `box_levels`, `boxes_note`, `table_count`, `cold_start`.
  - `POST /api/pages` (multipart `file`) → `render_pages` result; 415 detail `"Bounding boxes need a PDF or image."`; 400 empty; 413 over 20 MB; 422 `"Could not render this file: …"` when rendering raises.

- [ ] **Step 1: Write the failing tests**

`tests/test_pages.py` (PDFs generated with `reportlab` into a temp dir, PNG with Pillow):
```python
def test_pdf_two_pages_rendered(self):      # 612x792 then 842x595
    out = render_pages(pdf)
    self.assertEqual((out["page_count"], out["rendered_pages"], out["note"]), (2, 2, None))
    p1, p2 = out["pages"]
    self.assertEqual(max(p1["width_px"], p1["height_px"]), 1600)
    self.assertGreater(p2["width_px"], p2["height_px"])          # landscape kept
    self.assertTrue(p1["image"].startswith("data:image/jpeg;base64,"))
def test_cap_and_note(self):                 # 3-page PDF — Review Focus 4
    out = render_pages(pdf3, max_pages=2)
    self.assertEqual((out["page_count"], out["rendered_pages"]), (3, 2))
    self.assertEqual(out["note"], "Showing the first 2 of 3 pages.")
def test_png_single_page_not_upscaled(self): # 400x300 PNG
    out = render_pages(png)
    self.assertEqual((out["page_count"], out["pages"][0]["width_px"], out["pages"][0]["height_px"]), (1, 400, 300))
def test_office_rejected(self):
    with self.assertRaises(UnsupportedPagesFormat): render_pages(Path("x.docx"))
```

`tests/test_api.py` (FastAPI `TestClient`; replace `parser_runs.PARSER_FUNCTIONS["liteparse"]` / `["llamaparse"]` with fakes via `unittest.mock.patch.dict`):
```python
def test_parse_keeps_old_fields_and_adds_box_fields(self):
    r = client.post("/api/parse/liteparse", files={"file": ("a.pdf", pdf_bytes, "application/pdf")})
    body = r.json()
    for key in ("status", "parser_id", "parser_name", "filename", "format", "input_bytes",
                "latency_seconds", "output_bytes", "output_characters", "output_markdown", "metrics_note"):
        self.assertIn(key, body)
    self.assertEqual(body["box_levels"], ["block", "line"])
    self.assertEqual((body["table_count"], body["cold_start"], body["boxes_note"]), (1, True, None))
def test_docx_gets_empty_boxes_and_note(self):          # Review Focus 3
    r = client.post("/api/parse/liteparse", files={"file": ("a.docx", b"PK..", "application/octet-stream")})
    self.assertEqual((r.json()["boxes"], r.json()["box_levels"]), ([], []))
    self.assertEqual(r.json()["boxes_note"], "Bounding boxes need a PDF or image.")
def test_local_parsers_never_overlap(self):
    # patch PARSER_FUNCTIONS["liteparse"] and ["docling"] with fakes that sleep 0.2 s and record (start, end);
    # call parser_runs.run_parser directly from two threading.Threads at once (not via TestClient)
    # assert the two intervals don't overlap and both returned latencies are < 0.35 (waiting excluded)
def test_cloud_parser_not_blocked_by_local_lock(self):
    # hold LOCAL_PARSER_LOCK in the test, run run_parser("llamaparse", …) with a fast fake → returns promptly
def test_pages_endpoint_ok_and_errors(self):
    self.assertEqual(client.post("/api/pages", files={"file": ("a.pdf", pdf_bytes, "application/pdf")}).status_code, 200)
    r = client.post("/api/pages", files={"file": ("a.xlsx", b"PK..", "application/octet-stream")})
    self.assertEqual((r.status_code, r.json()["detail"]), (415, "Bounding boxes need a PDF or image."))
    self.assertEqual(client.post("/api/pages", files={"file": ("a.pdf", b"not a pdf", "application/pdf")}).status_code, 422)
```

The fake for the first test returns `{"markdown": "# Hi", "boxes": [<one block box>, <one line box>], "table_count": 1, "boxes_note": None, "cold_start": True}`.

- [ ] **Step 2: Run tests to verify they fail**

Run: backend tests command. Expected: ERROR `No module named 'backend.pages'`.

- [ ] **Step 3: Implement `backend/pages.py`**: PDFs with `pypdfium2.PdfDocument`, `scale = long_side_px / max(page.get_size())`, `page.render(scale=scale).to_pil()`; images with Pillow (`seek(0)`, `convert("RGB")`, `thumbnail((long_side_px, long_side_px))` so small images are not upscaled).

- [ ] **Step 4: Implement `backend/parser_runs.py`**
  - LiteParse: one lazily created module-level `LiteParse(output_format="markdown", quiet=True, extract_blocks=True, emit_word_boxes=True)`; `markdown = result.text or ""`; `cold_start` is `True` only on the call that created the instance.
  - Docling: one lazily created `DocumentConverter`, same `cold_start` rule; markdown = `export_to_markdown()`.
  - LlamaParse: same client call as today plus `expand=["markdown", "items"]`, tier `"fast"`; `boxes_note = "LlamaParse returned no item boxes at the 'fast' tier."` when it yields no boxes.
  - Azure: `analyze_layout`; markdown = `result.content or ""`.
  - Each function returns `ParseOutput`; empty markdown from LlamaParse still raises as today.

- [ ] **Step 5: Update `backend/main.py`**: extract `async def save_upload(file: UploadFile, extension: str) -> tuple[Path, int]` (existing 20 MB streaming logic) and use it in both endpoints; call `run_parser` through `fastapi.concurrency.run_in_threadpool`; keep the existing error mapping (504/502 with the temp path scrubbed); for extensions not in `PAGEABLE_EXTENSIONS` return `boxes=[]`, `box_levels=[]`, `boxes_note="Bounding boxes need a PDF or image."`; `box_levels = levels_of(boxes)`; run `render_pages` in the threadpool for `/api/pages`.

- [ ] **Step 6: Run tests to verify they pass**

Run: backend tests command. Expected: all PASS.

- [ ] **Step 7: Verify mappings against real local parser output (free, no cloud)**

Start the backend; `curl -F file=@documents/digital_pdf/synthetic_invoice.pdf http://127.0.0.1:8000/api/parse/liteparse` and the same for `docling`.
Expected: `status: success`; `box_levels` is `["block","line","word"]` for LiteParse and `["block"]` for Docling; the "INVOICE" heading box has `y0 < 0.25` (top of page) for both. If LiteParse's `extract_blocks` makes the parse noticeably slower (> 1.5× the `extract_blocks=False` time on this file) or changes `output_markdown`, set `extract_blocks=False` and record it in the README section of Task 7 (spec §8 call 4). Then ask the author before running the same two `curl` calls for `llamaparse` and `azure` (~1 page of credits each).

- [ ] **Step 8: Commit** (if allowed)

```bash
git add backend/pages.py backend/parser_runs.py backend/main.py tests/test_pages.py tests/test_api.py
git commit -m "feat(backend): page images endpoint, box fields, local-parser lock"
```

---

### Task 4: Frontend library — API types, parser list, box helpers, export

**Files:**
- Create: `frontend/src/lib/api.ts`, `frontend/src/lib/parsers.ts`, `frontend/src/lib/boxes.ts`, `frontend/src/lib/exportImage.ts`
- Create: `frontend/tests/boxes.test.ts`
- Modify: `frontend/src/App.tsx` (import `API`, `ParseResult`, `BenchmarkMetric`, `BenchmarkSummary`, `PARSERS` from lib instead of local definitions; no UI change yet)

**Interfaces:**
- Produces:
  - `lib/api.ts`: `API = 'http://127.0.0.1:8000'`; types `BoxKind`, `BoxLevel`, `Box`, `ParseResult` (existing fields + `boxes: Box[]; box_levels: BoxLevel[]; boxes_note: string | null; table_count: number | null; cold_start: boolean`), `PageImage`, `PagesResult`, `BenchmarkMetric`, `BenchmarkSummary` (moved from App.tsx); `parseFile(parserId: string, file: File): Promise<ParseResult>` and `fetchPages(file: File): Promise<PagesResult>` — both throw `Error(detail)` on non-2xx; `isPageable(filename: string): boolean` (same extensions as the backend).
  - `lib/parsers.ts`: `type ParserId = 'liteparse' | 'docling' | 'llamaparse' | 'azure'`; `type ParserInfo = { id: ParserId; name: string; detail: string; color: string; execution: 'local' | 'cloud' }`; `PARSERS: ParserInfo[]` (existing names/details/colours; LiteParse and Docling are `local`).
  - `lib/boxes.ts` (no relative value imports, so `node --test` can load it): `KIND_COLORS`, `KIND_LABELS: Record<BoxKind, string>` (`Titles, Text, Tables, Figures, Lists, Header/footer, Other`), `defaultLevel(levels): BoxLevel | null` (block > line > word), `finestLevel(levels): BoxLevel | null` (word > line > block), `visibleBoxes(boxes: Box[], page: number, level: BoxLevel | null, hidden: ReadonlySet<BoxKind>): Box[]`, `toPixelRect(box: Box, widthPx: number, heightPx: number): { x: number; y: number; w: number; h: number }`, `type Badge = 'fastest' | 'most_boxes' | 'most_text'`, `type CompareEntry = { parserId: string; status: 'queued' | 'running' | 'done' | 'failed'; result?: ParseResult; error?: string }`, `computeBadges(entries: CompareEntry[]): Record<string, Badge[]>`, `BADGE_LABELS: Record<Badge, string>` (`Fastest`, `Most detailed boxes`, `Most text`).
  - `lib/exportImage.ts`: `exportPagePng(page: PageImage, boxes: Box[], filename: string): Promise<void>`; `exportComparisonPng(panels: { title: string; subtitle: string; color: string; page: PageImage; boxes: Box[] }[], footer: string, filename: string): Promise<void>` — 2-column grid, each panel has a header band in the parser colour with title + subtitle, boxes drawn with kind colours (2 px stroke, ~12% fill), footer line at the bottom; downloads via `canvas.toBlob`.

- [ ] **Step 1: Write the failing tests** (`frontend/tests/boxes.test.ts`, `node:test` + `node:assert/strict`, import from `../src/lib/boxes.ts`)

```ts
test('defaultLevel and finestLevel', () => {
  assert.equal(defaultLevel(['line', 'word']), 'line'); assert.equal(defaultLevel([]), null)
  assert.equal(finestLevel(['block', 'line']), 'line')
})
test('visibleBoxes filters page, level and hidden kinds', () => { /* 4 boxes → expect exactly the page-1 line text box */ })
test('toPixelRect', () => {
  assert.deepEqual(toPixelRect(box(0.1, 0.1, 0.5, 0.2), 1000, 2000), { x: 100, y: 200, w: 400, h: 200 })
})
test('computeBadges ignores failed and running entries', () => { // Review Focus 2
  // A done 2.0s 10 line boxes 500 chars; B done 1.0s 3 block boxes 900 chars; C failed
  assert.deepEqual(computeBadges(entries), { A: ['most_boxes'], B: ['fastest', 'most_text'] })
})
test('computeBadges gives ties to all and nothing with < 2 successes', () => { ... })
test('computeBadges gives no most_boxes badge when the max is 0', () => { ... })
```
`most_boxes` counts each result's boxes at its own `finestLevel(result.box_levels)`.

- [ ] **Step 2: Run to verify failure**

Run: `wsl.exe -e bash -lc 'source ~/.nvm/nvm.sh && cd /mnt/d/Learn-Parser/frontend && node --test tests/'`
Expected: FAIL with `Cannot find module …/src/lib/boxes.ts`.

- [ ] **Step 3: Implement the four lib files and switch App.tsx imports.**

- [ ] **Step 4: Run frontend checks**

Run: frontend checks command. Expected: tests PASS, `tsc -b && vite build` succeeds, eslint reports no errors.

- [ ] **Step 5: Commit** (if allowed)

```bash
git add frontend/src/lib frontend/tests frontend/src/App.tsx
git commit -m "feat(frontend): API types, parser list, box helpers and PNG export"
```

---

### Task 5: Compare scheduling

**Files:**
- Create: `frontend/src/lib/compare.ts`
- Create: `frontend/tests/compare.test.ts`

**Interfaces:**
- Produces: `type RunTask = { id: string; execution: 'local' | 'cloud' }`; `type RunUpdate<T> = { status: 'running' } | { status: 'done'; value: T } | { status: 'failed'; error: string }`; `runCompare<T>(tasks: RunTask[], run: (id: string) => Promise<T>, onUpdate: (id: string, update: RunUpdate<T>) => void, isCancelled?: () => boolean): Promise<void>` — starts all cloud tasks at once, runs local tasks one after another in the given order, resolves when all have settled, never rejects; after `isCancelled()` returns true it starts nothing new and emits no more updates.

- [ ] **Step 1: Write the failing tests** (fake `run` with controllable delays; record start/end per id)

```ts
test('local tasks never overlap; cloud tasks start immediately', async () => { /* L1, L2 local 50 ms; C1, C2 cloud 80 ms
  assert both cloud starts < L1 end; assert L2 start >= L1 end */ })
test('a failing task does not stop the others', async () => { // Review Focus 2
  /* L1 rejects with Error('boom') → updates contain {status:'failed', error:'boom'} for L1 and 'done' for L2 and C1 */ })
test('cancel stops new local starts and later updates', async () => { // Review Focus 5
  /* isCancelled flips true when L1 finishes → L2 never starts; no updates after the flip */ })
test('emits running before done for each task', async () => { ... })
```

- [ ] **Step 2: Run to verify failure** — `node --test tests/` → FAIL, module not found.
- [ ] **Step 3: Implement `lib/compare.ts`** (no relative value imports).
- [ ] **Step 4: Run frontend checks** → all PASS.
- [ ] **Step 5: Commit** (if allowed): `git add frontend/src/lib/compare.ts frontend/tests/compare.test.ts && git commit -m "feat(frontend): compare scheduling (cloud parallel, local sequential)"`

---

### Task 6: Box viewer in the single-parser flow

**Files:**
- Create: `frontend/src/components/BoxViewer.tsx`, `frontend/src/components/FileDrop.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `lib/api.ts`, `lib/boxes.ts`, `lib/exportImage.ts` (Task 4).
- Produces:
  - `BoxViewer(props: { pages: PageImage[]; boxes: Box[]; levels: BoxLevel[]; note?: string | null; compact?: boolean; page?: number; onPageChange?: (page: number) => void; downloadName?: string })` — page is controlled when `page`/`onPageChange` are given, otherwise internal. Full mode: legend toggles (only kinds present), level switch (only when `levels.length > 1`, default `defaultLevel`), hover tooltip (kind + text), click-to-highlight synced with a side list of visible boxes, prev/next + "Page X of Y", zoom (fit width / 100% / 150%), "Download PNG". Compact mode: no side list, no zoom, smaller legend; page nav hidden when `onPageChange` is given (the parent drives it). Empty `boxes` → show `note` (or "This parser returned no boxes for this page.") over the page image.
  - `FileDrop(props: { file: File | null; onSelect: (file: File | undefined) => void; onClear: () => void })` — the existing drop zone + selected-file row, moved out of App.tsx unchanged in look.

- [ ] **Step 1: Build `FileDrop` and replace the inline drop zone in App.tsx.** Run frontend checks → PASS; the Benchmark page looks the same.
- [ ] **Step 2: Build `BoxViewer`.** SVG overlay over the `<img>`, `viewBox` = image pixel size, strokes `vector-effect="non-scaling-stroke"`; colours from `KIND_COLORS`; highlighted box gets a thicker stroke and ~30% fill.
- [ ] **Step 3: Wire it into App.tsx.** After a successful parse of a pageable file, call `fetchPages(file)` once per selected file (reset when the file changes) and render `BoxViewer` in the "Document preview" tab, with a loading state and the pages `note`; non-pageable files show "Bounding boxes need a PDF or image." Performance metrics gain a "Boxes found" card (total + per-level counts) and a "Tables detected" card (`table_count ?? 'Not available'`); the Processing time note reads "Includes model loading (first run)" when `cold_start`.
- [ ] **Step 4: Run frontend checks** → PASS.
- [ ] **Step 5: Manual check.** Run the app; parse `synthetic_invoice.pdf` with LiteParse, then Docling. Expected: boxes sit on the text; legend toggles hide kinds; level switch changes boxes; hover shows text; clicking a list entry highlights its box; Download PNG saves an image with boxes; a `.docx` shows the "needs a PDF or image" message.
- [ ] **Step 6: Commit** (if allowed): `git add frontend/src && git commit -m "feat(frontend): bounding-box viewer in document preview"`

---

### Task 7: Compare page, benchmark charts, README

**Files:**
- Create: `frontend/src/components/CompareView.tsx`, `frontend/src/components/BenchmarkCharts.tsx`
- Modify: `frontend/src/App.tsx` (nav item "Compare" with an icon from lucide, e.g. `Columns2`; render `CompareView`; render `BenchmarkCharts` inside the historical section above the cards)
- Modify: `README.md` (new "Bounding boxes and compare mode" section)

**Interfaces:**
- Consumes: `runCompare` (Task 5), `computeBadges`, `BADGE_LABELS`, `exportComparisonPng` (Task 4), `BoxViewer`, `FileDrop` (Task 6), `PARSERS`.
- Produces: `CompareView(props: { file: File | null; onSelectFile: (file: File | undefined) => void; onClearFile: () => void })` (App lifts `file` state so the Benchmark page's file carries over); `BenchmarkCharts(props: { metrics: BenchmarkMetric[] })`.

- [ ] **Step 1: Build `CompareView`.**
  - Parser checkboxes, all ticked by default; cloud parsers tagged "uses credits".
  - "Run comparison" calls `fetchPages(file)` (when pageable) and `runCompare` with `parseFile`. A run id kept in a ref is the `isCancelled` check, and it changes when the file changes or a new run starts.
  - Card grid: 2×2 on `xl`, stacked below. Each card has the parser colour accent, a status chip (queued / running with spinner / done / failed), badges, latency (with "includes model loading" when `cold_start`), box count, characters, and a compact `BoxViewer`.
  - One shared page navigator drives all cards.
  - A comparison table with columns Parser, Status, Latency, Boxes (per level, e.g. `42 block · 310 line · 1,980 word`), Characters, Tables detected (`Not available` for null), Badges.
  - A failed card shows its error text.
  - "Export comparison image" calls `exportComparisonPng` with the finished parsers' panels for the current page. Subtitle is e.g. `1.84 s · 310 boxes`; footer is `ParseBench · <filename> · page N`.
- [ ] **Step 2: Build `BenchmarkCharts`.** Read the `dataviz` skill first. Two `recharts` bar charts:
  - Median vs P95 latency (s) per parser.
  - Field recovery % vs table preservation % per parser.
  - Bars use each parser's identity colour via `<Cell>`: full opacity for the first series, ~45% for the second, with a legend explaining the two.
  - Null values render no bar and the tooltip says "Not measured".
- [ ] **Step 3: Wire both into App.tsx.** Lift `file` state, add the nav item, and place the charts in the historical section.
- [ ] **Step 4: Run frontend checks** → PASS; backend tests → PASS.
- [ ] **Step 5: Manual check.**
  - Run Compare on `synthetic_invoice.pdf` with LiteParse + Docling only (free). Expected: Docling shows "queued" until LiteParse finishes, both cards fill, the shared page nav moves both, the table and badges match the cards, and the export downloads one PNG with both panels.
  - Pick a new file mid-run: the old results never appear.
  - With the author's OK, run all four once on the same file.
  - Take screenshots of the single viewer, the compare page and the charts.
- [ ] **Step 6: README.** Write a short section covering:
  - what the box viewer and compare mode do;
  - that boxes need PDF/image input;
  - local-sequential / cloud-parallel scheduling and the "includes model loading" label;
  - LlamaParse `fast` tier note;
  - the test commands from this plan.
- [ ] **Step 7: Commit** (if allowed): `git add frontend/src README.md && git commit -m "feat: compare mode, benchmark charts, README"`

---

## Spec coverage

| Spec item | Task |
|---|---|
| §2.1 box viewer | 4, 6 |
| §2.2 compare mode, scheduling, badges, table, export | 4, 5, 7 |
| §2.3 charts | 7 |
| §2.4 colours | Global Constraints, 4, 6, 7 |
| §2.5 Azure single call; LiteParse Python API | 2, 3 |
| §7.1–7.2 box format and mappings | 1, 2 |
| §7.3 `/api/pages` | 3 |
| §7.4 component split | 4–7 |
| §7.5 tests and manual checks | every task; 3 step 7, 6 step 5, 7 step 5 |
| §7.6 threadpool, lock, cold start, Azure signature kept | 2, 3 |
| §7.7 branch, README | 1, 7 |
| §8 calls 1–5 | 3 (1, 2, 3, 4), 5 (1), 1–3 (5) |
