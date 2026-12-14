# Correctness Signals and Recommendation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show where parsers read different text (agreement colours, readings, a score per run), flag low-confidence words, and recommend a parser per document with a one-page PDF report.

**Architecture:** Pure Python modules (`agreement`, `doctype`, `costs`, `recommend`, `report`) computed on request from saved runs; three new endpoints on the existing `library_api` router; pure TypeScript helpers in `frontend/src/lib`, then the Box viewer, Compare cards and Document page use them.

**Tech Stack:** FastAPI, SQLite history (unchanged schema), pypdfium2, Pillow, reportlab (already dependencies); React 19 + TS + Tailwind, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-13-correctness-and-recommendation-design.md`

## Global Constraints

- No new dependencies. No schema change: confidence and longer text live in `boxes_gz`; everything else is computed on request.
- Nothing calls a cloud parser or the Claude API. Tests use fakes and synthetic boxes only.
- Caveat copy, verbatim: `Agreement means the parsers read the same text, not that the text is right.` (API `note`), and on the recommendation: `Agreement means the parsers read the same text, not that the text is right. Check the red areas on the page.`
- Costs are shown as estimates with "≈" everywhere.
- Low-confidence threshold: 0.8. Agreement thresholds: coverage < 0.6 disagree, ≥ 0.9 agree; region disagree when at least half of the others disagree or miss; 2-parser "agree" when score ≥ 0.9; winner margin 0.03; free alternative margin 0.05.
- Repo files are CRLF. Commit only when the user asks, from Git Bash.
- Backend tests: `wsl.exe -d Ubuntu-22.04 -e bash -c "cd /mnt/d/Learn-Parser && .venv/bin/python -m unittest discover -s tests -t ."`; frontend: `wsl.exe -d Ubuntu-22.04 -e bash -c "source ~/.nvm/nvm.sh >/dev/null; cd /mnt/d/Learn-Parser/frontend && npm test && npm run build && npm run lint"`.

## Builder rulings on gaps the spec leaves open

1. **Number tokens** also drop trailing decimal zeros (`4,520.00`, `$4,520` and `4520` are all `4520`; `1.50` is `1.5`), so formatting alone never counts as a number difference.
2. **Readings** are attached to `mixed` and `disagree` regions only; `unchecked` regions carry none.
3. **Truncated** = the run's finest level is `block` and some block text is exactly 300 or exactly 5000 characters (the old and new caps). Runs with word or line units compare words, so block truncation does not affect them.
4. **Recommendation agreement** is computed over each parser's latest *successful* run only. A partial latest run is listed with its status and no agreement, so it cannot shrink the shared pages for the others. Compare and Saved comparison still include partial runs the user chose.
5. **Verdict object** is always present: `parser_id: null` means "no pick" (fewer than 2 successful runs, exactly 2, or fewer than 2 runs with boxes). `headline` then says why.
6. **"N places"** for two disagreeing parsers = the larger of the two runs' `disagree` region counts.
7. **Agreement colour mode** shows block boxes only (regions are blocks). The all-pages ZIP/PDF downloads keep "By type"/"Black" styles; in agreement mode they use "By type" and the menu says so. "This page (PNG)" draws agreement colours.
8. **Low confidence on** switches the viewer to the finest level that has confidence values.
9. **Report image** is page 1 of the stored copy, with the winner's blocks coloured by agreement; with no winner, page 1 without boxes; Office files get no image.
10. **Rows** in the recommendation are only for parsers that have run on the document, in the order liteparse, docling, llamaparse, azure.

## Review Focus

1. Runs whose boxes cover different pages (a partial Docling run next to full runs): only pages every compared run covers are compared, boxes elsewhere stay grey. Test in Task 2.
2. Runs saved before this change (300-character block text, no `confidence`): flagged `truncated`, no toggle, nothing crashes. Tests in Tasks 2 and 7.
3. Office documents and LlamaParse runs with no items (no boxes): `not_compared` with a reason; recommendation says why there is no pick; report has no image. Tests in Tasks 2, 5, 6.
4. Large documents (30 pages × 400 words × 4 runs) must answer in seconds, not minutes. Test in Task 2.
5. Same number written differently by two parsers (`$4,520.00` vs `4520`) must not be called a number difference. Test in Task 2.

---

### Task 1: Fuller box text, Docling table text, confidence

**Files:**
- Modify: `backend/boxes.py` (`MAX_TEXT_CHARS`, `make_box`, `boxes_from_liteparse`, `boxes_from_docling`, `boxes_from_azure`)
- Modify: `frontend/src/lib/api.ts` (`Box`)
- Test: `tests/test_boxes.py`

**Interfaces:**
- Produces: `MAX_TEXT_CHARS = 5000`; `OLD_MAX_TEXT_CHARS = 300`; `make_box(..., text, confidence: float | None = None)` adds `"confidence": round(c, 4)` only when not None; TS `Box.confidence?: number`.

- [ ] **Step 1: Write the failing tests** (in `tests/test_boxes.py`)

```python
def test_keeps_text_up_to_5000_chars(self):  # MakeBoxTests, replaces the 300 assertion
    box = make_box(1, 0, 0, 10, 10, 100, 100, "text", "block", "x" * 6000)
    self.assertEqual(len(box["text"]), 5000)

def test_confidence_only_when_given(self):
    self.assertNotIn("confidence", make_box(1, 0, 0, 10, 10, 100, 100, "text", "word", "a"))
    self.assertEqual(make_box(1, 0, 0, 10, 10, 100, 100, "text", "word", "a", confidence=0.91234)["confidence"], 0.9123)

def test_liteparse_ocr_confidence_on_lines_and_words(self):
    # lp_item gains confidence=None kwarg; item confidence 0.62 → line and its words carry 0.62; None → no key
def test_docling_table_text_from_cells(self):
    # table item with data.table_cells [(row1,col0,"B"),(row0,col1,"Qty"),(row0,col0,"Item"),(row1,col1,"2")]
    # → box text "Item Qty\nB 2" (rows by start_row_offset_idx, cells by start_col_offset_idx)
def test_azure_word_confidence(self):
    # word with confidence=0.5 → word box confidence 0.5; lines and paragraphs have no key
```

- [ ] **Step 2: Run** `... -m unittest tests.test_boxes -v` → Expected: the five new tests FAIL (text length 300, unexpected kwarg `confidence`, table text empty).

- [ ] **Step 3: Implement.** `make_box` gains `confidence=None`; LiteParse passes `getattr(item, "confidence", None)` to the line and to each of its words; Azure passes `getattr(word, "confidence", None)` to words; Docling: when `item` has `data.table_cells` and no text, text = rows joined by `\n`, each row's cell texts joined by a space, ordered by `start_row_offset_idx` then `start_col_offset_idx`. `Box` type: `confidence?: number`.

- [ ] **Step 4: Run** the same command → Expected: all `tests.test_boxes` PASS.

---

### Task 2: Agreement engine

**Files:**
- Create: `backend/agreement.py`
- Test: `tests/test_agreement.py`

**Interfaces:**
- Consumes: run dicts shaped like `history.get_run` (`id`, `parser_id`, `status`, `boxes`); `OLD_MAX_TEXT_CHARS`, `MAX_TEXT_CHARS` from Task 1.
- Produces:
  - `NOTE = "Agreement means the parsers read the same text, not that the text is right."`
  - `tokens(text: str) -> list[str]`
  - `compare_runs(runs: list[dict]) -> dict` returning `{"runs": [RunResult…], "note": NOTE}`, where `RunResult = {"run_id", "parser_id", "agreement": float | None, "compared_with": list[int], "truncated": bool, "not_compared": str | None, "regions": [{"box_index", "status", "numbers_differ", "readings"?}]}`. `readings` keys are run ids as strings. Runs keep input order.

- [ ] **Step 1: Write the failing tests** (synthetic boxes; helper `word(page, x0, y0, x1, y1, text)` and `block(...)`)

```python
class TokenTests(unittest.TestCase):
    def test_lowercase_nfkc_and_punctuation(self):
        self.assertEqual(tokens("Ｉnvoice No: A-12"), ["invoice", "no", "a", "12"])
    def test_numbers_drop_separators_currency_and_trailing_zeros(self):
        self.assertEqual(tokens("Total $4,520.00"), ["total", "4520"])
        self.assertEqual(tokens("4520 1.50 0.0"), ["4520", "1.5", "0"])

class CompareTests(unittest.TestCase):
    def test_identical_runs_agree_everywhere(self):        # 3 runs, same words → every region "agree", agreement 1.0
    def test_number_difference_is_red_with_readings(self):
        # P (run 1) block "Total 4,520.00" over its words; Q (run 2) words "Total 4,620.00"; R (run 3) same as P
        # → Q disagrees (number), R agrees: 1 of 2 others disagree = at least half → region "disagree",
        #   numbers_differ True, readings == {"1": "Total 4,520.00", "2": "Total 4,620.00", "3": "Total 4,520.00"}
    def test_missing_text_is_missing_and_lowers_score(self):  # Q has nothing in P's region → disagree; P agreement < 1
    def test_partial_coverage_is_mixed(self):                # coverage between 0.6 and 0.9 → "mixed"
    def test_single_token_region_is_unchecked(self):          # P has 1 token → "unchecked", no readings
    def test_block_only_parser_units_are_its_blocks(self):    # Docling-style blocks vs word runs: block larger than a region counts when it covers ≥ half the region
    def test_only_shared_pages_compared(self):                # partial run with page 1 only → regions only on page 1
    def test_run_without_boxes_not_compared(self):            # boxes [] → not_compared "This run has no boxes.", agreement None, regions []
    def test_failed_run_not_compared(self):                   # status "failed" → not_compared "This run failed."
    def test_fewer_than_two_comparable_runs(self):            # all agreement None, regions []
    def test_truncated_flag_for_old_block_text(self):         # block-only run with a 300-char block → truncated True; word run → False
    def test_reading_order_left_to_right_on_a_line(self):     # words at y0 .100/.102, given right-to-left → reading "Total 4,520.00"
    def test_large_document_is_fast(self):                    # 4 runs × 30 pages × 400 words + 40 blocks/page → compare_runs < 10 s
```

- [ ] **Step 2: Run** `... -m unittest tests.test_agreement -v` → Expected: ERROR `No module named 'backend.agreement'`.

- [ ] **Step 3: Implement `backend/agreement.py`** following the spec's Agreement section and rulings 1–3. Group units and regions by page first (performance). Overlap rule: unit in region when `inter ≥ 0.5 × unit_area` or `inter ≥ 0.5 × region_area`. Reading order: sort units by vertical centre; a unit joins the current line when its centre lies within the first unit's `[y0, y1]`; each line sorted by `x0`; texts joined by spaces, lines by spaces; cut to 300 characters. Token multisets via `collections.Counter`; coverage `sum((p & q).values()) / sum(p.values())`; "number of P not in Q" uses set membership. Page F1 with both sides empty = 1.0.

- [ ] **Step 4: Run** → Expected: all `tests.test_agreement` PASS.

---

### Task 3: `GET /api/agreement`

**Files:**
- Modify: `backend/library_api.py`
- Test: `tests/test_library_api.py` (new class `AgreementEndpointTests`)

**Interfaces:**
- Consumes: `compare_runs` (Task 2), `history.get_run`.
- Produces: `GET /api/agreement?runs=1,2[,3,4]` → `{"document_id": str, **compare_runs(...)}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_agreement_for_two_runs(self):        # two runs with word boxes → 200, document_id, len(runs) == 2, note present
def test_bad_run_lists_are_400(self):          # "1", "1,2,3,4,5", "a,b", "1,1" → 400 "Pass 2 to 4 different run ids, like runs=12,13."
def test_missing_run_is_404(self):             # → 404 "Run 999 not found."
def test_runs_of_different_documents_are_400(self):  # → 400 "These runs are of different documents."
```

- [ ] **Step 2: Run** `... -m unittest tests.test_library_api -v` → Expected: new tests FAIL with 404 (route missing).
- [ ] **Step 3: Implement** the route (`runs: str = ""` query, split on commas).
- [ ] **Step 4: Run** → Expected: PASS.

---

### Task 4: Document type and cost table

**Files:**
- Create: `backend/doctype.py`, `backend/costs.py`
- Test: `tests/test_doctype.py`, `tests/test_costs.py`

**Interfaces:**
- Produces:
  - `document_type(path: Path, extension: str) -> dict` → `{"type": "digital" | "scanned" | "mixed", "pages": int | None, "scanned_pages": int}`; images `scanned` (1 page); Office `digital` (`pages` None); unreadable PDF → `None`.
  - `COSTS: dict[str, dict]` with `per_page`, `source`, `checked` (`"2026-12-13"`); `cost_per_page(parser_id) -> float | None`; `cost_for(parser_id, pages: int | None) -> float | None` (None when pages is None).

- [ ] **Step 1: Write the failing tests**

```python
def test_digital_pdf(self):   # tests.helpers.make_pdf (drawString on every page) → {"type": "digital", "pages": 2, "scanned_pages": 0}
def test_scanned_pdf(self):   # reportlab page with only drawImage of a PNG → "scanned"
def test_mixed_pdf(self):     # one text page + one image-only page → "mixed", scanned_pages 1
def test_image_and_office(self):  # .png → scanned, pages 1; .docx → digital, pages None
def test_costs(self):         # liteparse/docling 0.0; llamaparse 0.00125; azure 0.01; cost_for("azure", 9) == 0.09; unknown → None
```

- [ ] **Step 2: Run** `... -m unittest tests.test_doctype tests.test_costs -v` → Expected: ERROR module not found.
- [ ] **Step 3: Implement** (pypdfium2 `page.get_textpage().count_chars()`, extension sets from `backend.pages.PAGEABLE_EXTENSIONS`; sources copied from the spec table).
- [ ] **Step 4: Run** → Expected: PASS.

---

### Task 5: Recommendation

**Files:**
- Create: `backend/recommend.py`
- Modify: `backend/library_api.py` (route)
- Test: `tests/test_recommend.py`, `tests/test_library_api.py` (`RecommendationEndpointTests`)

**Interfaces:**
- Consumes: `compare_runs`, `document_type`, `cost_per_page`, `cost_for`, `history.get_document`, `history.get_run`, `stored_copy`.
- Produces:
  - `CAVEAT` (spec text, Global Constraints), `PARSER_ORDER = ("liteparse", "docling", "llamaparse", "azure")`, `LOW_CONFIDENCE = 0.8`.
  - `latest_runs(runs: list[dict]) -> list[dict]` (per parser: newest success, else newest of any status; PARSER_ORDER).
  - `low_confidence_count(boxes: list[dict]) -> int | None`.
  - `recommend(document: dict, latest: list[dict], agreement: dict | None, doctype: dict | None) -> dict` → `{"document_id", "filename", "doctype", "rows": [Row], "verdict": {"parser_id": str | None, "headline": str, "reasons": [str], "alternative": str | None}, "caveats": [str]}`; `Row = {"parser_id", "parser_name", "run_id", "status", "latency_seconds", "cold_start", "table_count", "agreement", "low_confidence", "cost_per_page", "cost_document", "disagree_regions"}`.
  - `GET /api/documents/{id}/recommendation` (404 for unknown document).

- [ ] **Step 1: Write the failing tests** (`recommend` with hand-made rows and agreement dicts; exact strings)

```python
def test_fewer_than_two_successes(self):
    # verdict == {"parser_id": None, "headline": "Run at least two parsers on this document to compare them.", "reasons": [], "alternative": None}
def test_two_that_agree_names_cheaper_and_faster(self):
    # liteparse 0.95 (free, 1.2 s) and azure 0.95 (0.01, 4.5 s) → parser_id None,
    # headline "LiteParse and Azure DI read this document the same way (95% agreement)."
    # reasons ["LiteParse is cheaper: free vs ≈$0.0100 per page.", "LiteParse is faster: 1.2 s vs 4.5 s.", "Run a third parser to pick a winner."]
def test_two_that_disagree(self):
    # 0.70 each, disagree regions 3 and 5 → headline "LiteParse and Azure DI disagree in 5 places. Run a third parser to see which one is right."
def test_three_best_agreement_wins(self):     # azure .96, liteparse .80, docling .82 → azure; headline "Use Azure DI for documents like this one."
def test_within_margin_cheapest_then_fastest(self):  # azure .96, liteparse .94, docling .945 → liteparse/docling free; faster warm one wins
def test_free_alternative(self):              # azure .96 wins, liteparse .92 → alternative "LiteParse agrees almost as well (92%) and is free: pick it if cost matters."
def test_reasons_include_doctype_tables_time_cost_low_confidence(self):
    # scanned 9 of 9 → "This PDF is scanned on all 9 pages, so every parser had to read it with OCR."
    # "It found 2 tables." / "It took 4.5 s on this document." / "It costs about $0.0100 per page (≈$0.09 for this document)." / "It flagged 37 words under 80% confidence: check those first."
def test_partial_and_failed_latest_runs_are_listed_without_agreement(self)
def test_no_boxes_means_no_pick(self):        # 3 successes, 2 without boxes → parser_id None, headline "ParseBench can't compare these runs on the page: Docling and LlamaParse returned no boxes."
def test_truncated_runs_add_a_caveat(self):   # "Docling was saved before ParseBench kept full text. Run it again for a full comparison."
def test_caveat_always_first(self)
def test_endpoint(self):                       # 2 seeded runs → 200 with rows/verdict; unknown id → 404 "Document not found."
```

- [ ] **Step 2: Run** `... -m unittest tests.test_recommend -v` → Expected: ERROR module not found.
- [ ] **Step 3: Implement** the spec's rules 1–3 with rulings 4–6 and 10. Sort key within the 0.03 margin: `(cost_per_page, cold_start, latency_seconds)`. Percentages `round(x * 100)`. Time `f"{s:.1f} s"`, cost per page `f"${c:.4f}"`, document cost `f"${c:.2f}"`, free = "free". Reasons only for facts that are known. Route loads latest runs with `history.get_run`, agreement over latest *successful* runs (ruling 4), doctype from `stored_copy` (None when the copy is missing).
- [ ] **Step 4: Run** → Expected: PASS, and `tests.test_library_api` PASS.

---

### Task 6: PDF report

**Files:**
- Create: `backend/report.py`
- Modify: `backend/annotate.py` (`AGREEMENT_COLORS`, `draw_agreement`), `backend/library_api.py` (route)
- Test: `tests/test_report.py`, `tests/test_annotate.py`

**Interfaces:**
- Consumes: Task 5's `recommend` output and route assembly; `iter_page_images`.
- Produces:
  - `AGREEMENT_COLORS = {"agree": "#10b981", "mixed": "#f59e0b", "disagree": "#ef4444", "unchecked": "#94a3b8"}` (same values in the frontend).
  - `draw_agreement(image, boxes: list[dict], statuses: dict[int, str]) -> Image` (statuses keyed by index into `boxes`; missing → unchecked).
  - `build_report(recommendation: dict, page_image: Image | None, generated: str) -> bytes` (A4, platypus).
  - `GET /api/documents/{id}/report.pdf` → `application/pdf`, `Content-Disposition: attachment; filename="<stem>-parsebench-report.pdf"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_draw_agreement_colours(self):   # green/red rects at expected pixels; unknown index grey
def test_report_text(self):              # pypdfium2 text of page 1 contains filename, headline, every reason, CAVEAT start, "≈", "Generated 2026-12-13"
def test_report_without_image(self):     # page_image None → valid PDF (starts b"%PDF")
def test_report_endpoint(self):          # seeded PDF document + 2 runs → 200, content-type application/pdf, attachment filename; unknown id → 404
```

- [ ] **Step 2: Run** `... -m unittest tests.test_report tests.test_annotate -v` → Expected: ERROR / ImportError.
- [ ] **Step 3: Implement** with ruling 9. Layout: title, facts line ("PDF · 9 pages · scanned"), verdict box (headline bold, reasons as bullets, alternative, caveats in small grey), table (Parser, Status, Time, ≈Cost/page, ≈Cost here, Tables, Agreement, Low-confidence words), then the page image scaled to the remaining width/height; footer "Generated <date> by ParseBench".
- [ ] **Step 4: Run** → Expected: PASS.

---

### Task 7: Frontend helpers and API calls

**Files:**
- Create: `frontend/src/lib/agreement.ts`, `frontend/src/lib/recommend.ts`
- Modify: `frontend/src/lib/libraryApi.ts`
- Test: `frontend/tests/agreement.test.ts`, `frontend/tests/recommend.test.ts`

**Interfaces:**
- Produces (`agreement.ts`): types `AgreementStatus`, `AgreementRegion`, `RunAgreement`, `AgreementResult`; `AGREEMENT_COLORS`, `AGREEMENT_LABELS` (`Same text`, `Partly the same`, `Different`, `Not checked`); `LOW_CONFIDENCE = 0.8`; `statusByBox(regions) -> Map<number, AgreementRegion>`; `formatAgreement(value: number | null | undefined) -> string` (`'94%'` / `'—'`); `lowConfidence(boxes) -> { level: BoxLevel; count: number } | null` (finest level with confidence values; null when none); `agreementRunIds(entries: CompareEntry[]) -> number[] | null`; `differingNumbers(readings: Record<string, string>) -> Set<string>` (same normalisation as the backend); `numberToken(word) -> string | null`.
- Produces (`recommend.ts`): types `DocType`, `RecommendationRow`, `Verdict`, `Recommendation`; `formatCost(perPage: number | null) -> string` (`'Free'`, `'≈$0.0100'`, `'—'`); `docTypeLabel(doctype) -> string | null` (`'Scanned (all 9 pages)'`, `'Mixed: 3 of 9 pages scanned'`, `'Digital (text layer on every page)'`); `summaryText(rec, filename) -> string`.
- Produces (`libraryApi.ts`): `getAgreement(runIds: number[]): Promise<AgreementResult>`, `getRecommendation(documentId: string): Promise<Recommendation>`, `reportUrl(documentId: string): string`.

- [ ] **Step 1: Write the failing tests** (node:test + assert)

```ts
test('agreementRunIds waits for running entries and needs two saved runs', …)  // queued/running → null; one saved → null; [done 12, done 13, failed 14 (runId 14)] → [12, 13]
test('formatAgreement', …)          // 0.944 → '94%', null → '—'
test('lowConfidence counts finest level under 0.8', …)  // old boxes without confidence → null
test('differingNumbers', …)         // {"1":"Total 4,520.00","2":"Total 4,620","3":"Total $4520"} → numbers missing from some reading: Set{'4520','4620'}; all equal → empty Set
test('formatCost and docTypeLabel', …)
test('summaryText', …)              // headline, reasons as "- " lines, alternative, then one line per row "LiteParse: success, 1.2 s, Free, agreement 94%", then the caveat
```

- [ ] **Step 2: Run** `npm test` → Expected: FAIL (cannot find module).
- [ ] **Step 3: Implement** (type-only imports of `api.ts`/`boxes.ts`, `.ts` extensions so `node --test` loads them).
- [ ] **Step 4: Run** `npm test && npm run build && npm run lint` → Expected: PASS.

---

### Task 8: Box viewer: Agreement mode, readings, Low confidence

**Files:**
- Modify: `frontend/src/components/BoxViewer.tsx`, `frontend/src/lib/exportImage.ts`

**Interfaces:**
- Consumes: Task 7 helpers.
- Produces: `BoxViewerProps` gains `agreement?: RunAgreement | null` and `runLabels?: Record<string, string>` (run id → card label). `exportPagePng(page, boxes, filename, style, colorOf?: (box) => string)`.

- [ ] **Step 1:** Agreement option in the style switcher only when `agreement` has regions; selecting it forces block level (ruling 7), colours each block by `statusByBox`, shows a legend (four statuses with counts on this page) and the caveat line; clicking a block opens a readings panel (status, each run's label and reading, differing numbers in bold; "No readings: the other parsers' text matched here." for agree, "Too little text here to compare." for unchecked). Truncated → amber line "Saved before full text was kept. Run this parser again for a full comparison."
- [ ] **Step 2:** Low confidence toggle when `lowConfidence(boxes)` is not null: switches level (ruling 8), red outline on boxes below 0.8, text "37 words under 80% confidence".
- [ ] **Step 3:** PNG export passes agreement colours in agreement mode; ZIP/PDF footnote says "Coloured by type (agreement colours are on screen and in This page)".
- [ ] **Step 4: Run** `npm test && npm run build && npm run lint` → Expected: PASS.

---

### Task 9: Compare and Saved comparison show agreement

**Files:**
- Modify: `frontend/src/components/ComparisonResults.tsx`

**Interfaces:**
- Consumes: `agreementRunIds`, `getAgreement`, `formatAgreement`, Task 8 props.

- [ ] **Step 1:** Fetch `getAgreement(ids)` when `agreementRunIds(entries)` changes to a non-null list (key = ids joined); ignore stale responses; error → one rose line "Could not check agreement: <message>".
- [ ] **Step 2:** Card: "Agreement 94%" chip under the stats with `compared_with` count ("with 2 other parsers"); `not_compared` reason as a grey line; save failed (run id null) → "Not in the agreement check (not saved)". Pass `agreement` and `runLabels` to `BoxViewer`.
- [ ] **Step 3:** Table gains an **Agreement** column; the caveat line under the Results heading once agreement is shown.
- [ ] **Step 4: Run** `npm test && npm run build && npm run lint` → Expected: PASS.

---

### Task 10: Document page recommendation, report, README

**Files:**
- Modify: `frontend/src/components/DocumentsView.tsx`, `README.md`

- [ ] **Step 1:** `DocumentDetailPanel` loads `getRecommendation(doc.id)` after the document; doc type label under the facts line.
- [ ] **Step 2:** **Recommendation** card above "How the parsers did": verdict headline (winner's colour dot when `parser_id`), reasons list, alternative, caveats, **Download report** (`<a href={reportUrl}>`), **Copy summary** (`navigator.clipboard.writeText(summaryText(rec, doc.filename))`, button says "Copied" for 2 s; failure → "Could not copy"). Loading skeleton; error line on failure.
- [ ] **Step 3:** "How the parsers did" gains **Agreement** (from the row whose `run_id` is the latest success run) and **≈ Cost/page** (`formatCost`) columns; empty-row colSpan updated.
- [ ] **Step 4:** README section "Is the text right? Agreement, confidence and the recommendation": what agreement means and does not mean, colours, low-confidence words, the recommendation rules in short, the report, and "Costs are estimates: edit `backend/costs.py` to match your plan."
- [ ] **Step 5: Run** both suites → Expected: PASS.
