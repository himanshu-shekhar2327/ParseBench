# Parse Time Limits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** No parse runs past 10 minutes; the user sees elapsed time and a slow-parse note; Docling keeps finished pages as a `partial` run.

**Architecture:** Each parser call gets the SDK's own deadline (Docling `document_timeout`, Azure `poller.result(timeout)`, LlamaParse `parse(timeout)`, LiteParse `parse_timeout`). A Docling timeout returns output plus a note; the API saves and returns it with the new status `partial`. The frontend adds a ticking elapsed timer and shows `partial` everywhere a status is shown.

**Tech Stack:** FastAPI, unittest (backend, run in WSL); React + TypeScript, `node --test` (frontend).

**Spec:** `docs/superpowers/specs/2026-12-13-parse-time-limits-design.md`

## Global Constraints

- One limit for every parser: `PARSE_TIME_LIMIT_SECONDS = 600` (backend), `PARSE_TIME_LIMIT_MINUTES = 10` (frontend, same value).
- Slow-parse note appears at `SLOW_PARSE_SECONDS = 120`.
- Partial note copy: `Docling stopped at the 10-minute limit after {done} of {total} pages. The output covers those pages only.`; when counts are unknown: `Docling stopped at the 10-minute limit. The output covers only the pages it finished.`
- Cloud timeout copy: `{Name} took longer than 10 minutes, so ParseBench stopped waiting. The job may still finish, and be billed, in {LlamaCloud|Azure}.`
- Slow note copy: `Still parsing after 2 minutes. Scanned pages need OCR, which is slow on a CPU. Every parser stops at 10 minutes; Docling keeps the pages it finished.`
- Status label for `partial`: `Partial` (amber, like `Timed out`).
- Backend tests: `wsl.exe -d Ubuntu-22.04 -e bash -c "cd /mnt/d/Learn-Parser && .venv/bin/python -m unittest discover -s tests -t ."`
- Frontend checks: `wsl.exe -d Ubuntu-22.04 -e bash -c "source ~/.nvm/nvm.sh && cd /mnt/d/Learn-Parser/frontend && npm test && npm run build && npm run lint"`
- Commits only with the user's OK (they have not asked yet); leave changes in the working tree.

## Review Focus

1. Docling timing out before any page finished: output is empty, status still `partial`, note says "after 0 of N pages" (test in Task 1).
2. Docling `PARTIAL_SUCCESS` for a reason other than a timeout (a page failed): stays `success`, no note (test in Task 1).
3. A partial run in Compare must not win "Fastest" (it stopped early) (test in Task 3).
4. A saved partial run opened from history shows its output and boxes, not only the error box (Task 4, manual check after build).
5. Azure poller returning `None` at the deadline must not crash with `AttributeError` on `.content` (test in Task 1).

---

### Task 1: Deadlines for every parser

**Files:**
- Modify: `backend/parser_runs.py`
- Modify: `parsers/azure_parser.py`
- Test: `tests/test_parser_runs.py`, `tests/test_azure_parser.py`

**Interfaces:**
- Produces: `PARSE_TIME_LIMIT_SECONDS: int = 600` (replaces `LITEPARSE_TIMEOUT_SECONDS`); `ParseOutput` gains `partial_note: str | None` (every parser function sets it; only Docling sets non-None); `azure_parser.analyze_layout(file_path, timeout: float | None = None)` raises builtin `TimeoutError` when the poller is not done after `timeout`.

- [ ] **Step 1: Write the failing tests** in `tests/test_parser_runs.py`:
  - `test_new_liteparse_bounds_each_parse`: update to `parser_runs.PARSE_TIME_LIMIT_SECONDS` (== 600).
  - `DoclingTimeLimitTests.test_converter_has_document_timeout_for_pdf_and_images`: with real `_new_docling()` (no model loads at construction), `converter.format_to_options[InputFormat.PDF].pipeline_options.document_timeout == 600` and same for `InputFormat.IMAGE`.
  - `test_timeout_returns_partial_note`: fake converter whose `convert()` returns `ns(document=…, status="partial_success", errors=[ns(category="timeout", error_message="Pipeline stage timeout: processed 6/40 pages successfully, 34 pages failed or incomplete.")])` → `partial_note == "Docling stopped at the 10-minute limit after 6 of 40 pages. The output covers those pages only."`
  - `test_timeout_before_any_page`: message with `processed 0/12` → note says `after 0 of 12 pages`.
  - `test_timeout_without_counts`: message without counts → unknown-count copy.
  - `test_partial_success_without_timeout_is_not_partial`: errors with `category="unknown"` → `partial_note is None`.
  - `LlamaParseTimeLimitTests`: patch `llama_cloud.LlamaCloud` with a fake whose `parsing.parse(**kw)` records `kw["timeout"]` (== 600) and raises `llama_cloud.PollingTimeoutError`; `parse_with_llamaparse` raises `ParserTimeout` with the LlamaCloud copy. Set `LLAMA_CLOUD_API_KEY` via `mock.patch.dict(os.environ, …)`.
  - `AzureTimeLimitTests.test_azure_timeout_becomes_parser_timeout`: patch `parsers.azure_parser.analyze_layout` to raise `TimeoutError` → `ParserTimeout` with the Azure copy; and it is called with `timeout=600`.
  In `tests/test_azure_parser.py`: `test_poller_not_done_raises_timeout_error`: poller mock with `done.return_value = False`, `result.return_value = None`; `analyze_layout(path, timeout=5)` raises `TimeoutError`; `poller.result` called with `timeout=5`. Existing tests set `poller.done.return_value = True`.

- [ ] **Step 2: Run the backend tests; the new ones fail** (`AttributeError: PARSE_TIME_LIMIT_SECONDS`, missing `partial_note`).

- [ ] **Step 3: Implement.**
  - `_new_docling()`: `DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=ThreadedPdfPipelineOptions(document_timeout=…)), InputFormat.IMAGE: ImageFormatOption(pipeline_options=ThreadedPdfPipelineOptions(document_timeout=…))})` — `ThreadedPdfPipelineOptions()` is the pipeline's own default, so nothing else changes.
  - `_docling_partial_note(conversion) -> str | None`: a timeout error is one whose `category` (enum `.value` or plain string) equals `"timeout"`; counts from `re.search(r"processed (\d+)/(\d+) pages", message, re.I)`.
  - `parse_with_llamaparse`: pass `timeout=PARSE_TIME_LIMIT_SECONDS`; `except PollingTimeoutError` → `ParserTimeout`.
  - `analyze_layout`: `result = poller.result(timeout=timeout)`; `if not poller.done(): raise TimeoutError(...)`.
  - `parse_with_azure`: `analyze_layout(file_path, timeout=PARSE_TIME_LIMIT_SECONDS)`; `except TimeoutError` → `ParserTimeout`.
  - LiteParse's message becomes `LiteParse took longer than 10 minutes and was stopped.` (unchanged text, now from the shared constant).

- [ ] **Step 4: Run the backend tests; all pass** (92 old + new).

### Task 2: `partial` status through the API

**Files:**
- Modify: `backend/main.py` (`parse_document`)
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `ParseOutput.partial_note` (Task 1).
- Produces: `POST /api/parse/{id}` answers 200 with `status: "partial"` and `error: <note>` when `partial_note` is set; the run is saved with `status="partial"`, `error=<note>`, its Markdown, boxes and latency. Otherwise `status: "success"` and no `error` key change from today.

- [ ] **Step 1: Write the failing tests** in `ParseEndpointTests` (they use `fake_output(partial_note=…)`; `fake_output` gains `partial_note: None` by default):
  - `test_partial_run_returns_200_with_note`: body `status == "partial"`, `error == note`, `output_markdown == "# Hi"`, boxes present.
  - `test_partial_run_is_saved_with_output`: `history.get_run(body["run_id"])` (or the existing history read helper) has `status == "partial"`, `error == note`, Markdown `"# Hi"`.
  - Use the history temp-dir setup the other API tests use.

- [ ] **Step 2: Run; the new tests fail.**

- [ ] **Step 3: Implement** in `parse_document`: `status = "partial" if output.get("partial_note") else "success"`; pass `status`/`error=partial_note` to `_save_run`; add `"status": status` and `"error": partial_note` to the response.

- [ ] **Step 4: Run the backend tests; all pass.**

### Task 3: Frontend logic (timer helpers, badges, saved runs)

**Files:**
- Create: `frontend/src/lib/elapsed.ts`, `frontend/tests/elapsed.test.ts`
- Modify: `frontend/src/lib/boxes.ts` (`CompareEntry`, `computeBadges`), `frontend/src/lib/library.ts` (`RunStatus`, `runToEntry`)
- Test: `frontend/tests/boxes.test.ts`, `frontend/tests/library.test.ts`

**Interfaces:**
- Produces: `formatElapsed(seconds: number): string` (`0 → "0:00"`, `42 → "0:42"`, `725 → "12:05"`, negatives → `"0:00"`); `SLOW_PARSE_SECONDS = 120`; `PARSE_TIME_LIMIT_MINUTES = 10`; `SLOW_PARSE_NOTE` (copy above). `CompareEntry.startedAt?: number` (ms, `Date.now()`). `isPartial(result: Pick<ParseResult,'status'>): boolean`. `RunStatus` includes `'partial'`. `elapsed.ts` has no runtime relative imports (`node --test` loads it directly).

- [ ] **Step 1: Write the failing tests:** `elapsed.test.ts` (the four `formatElapsed` cases); `boxes.test.ts` `partial runs get no badges` (two done entries, the faster one `status: 'partial'` → only the other gets `fastest`; with one success + one partial → `{}`); `library.test.ts` `a saved partial run loads as a finished card` (`runToEntry` of a `partial` run → `status: 'done'`, `result.status === 'partial'`).
- [ ] **Step 2: Run `npm test`; the new tests fail.**
- [ ] **Step 3: Implement.** `computeBadges` counts only entries whose `result.status !== 'partial'`. `runToEntry`: `success` or `partial` → `'done'`. The documents page's "latest successful run" stays `status === 'success'` only.
- [ ] **Step 4: Run `npm test`; all pass.**

### Task 4: Frontend screens and README

**Files:**
- Create: `frontend/src/lib/useElapsed.ts` (`useElapsedSeconds(startedAt: number | null): number`, 1 s interval, 0 when null)
- Modify: `frontend/src/App.tsx`, `frontend/src/components/CompareView.tsx`, `frontend/src/components/ComparisonResults.tsx`, `frontend/src/components/RunDetail.tsx`, `frontend/src/components/RunsHistoryView.tsx`, `frontend/src/components/DocumentsView.tsx`, `README.md`

**Interfaces:**
- Consumes: Task 3 exports.

- [ ] **Step 1: Benchmark (`App.tsx`).** `parseStartedAt` state set in `runParser`, cleared in `finally`; button label `Parsing… {formatElapsed(s)}`; at ≥ `SLOW_PARSE_SECONDS` show `SLOW_PARSE_NOTE` (amber, `role="status"`) under the header; when `result.status === 'partial'`, an amber banner `Partial: {result.error}` above the output, and the "Parser status" metric reads `Partial`.
- [ ] **Step 2: Compare.** `CompareView` sets `startedAt: Date.now()` on the `running` update. `ComparisonResults`: the running chip shows `Running {formatElapsed}`; a running card past `SLOW_PARSE_SECONDS` shows `SLOW_PARSE_NOTE`; a done entry with a partial result shows an amber `Partial` chip and its note.
- [ ] **Step 3: Saved runs.** `RunDetail`: `STATUS_LABEL.partial = 'Partial'`, amber chip; for `partial`, show the note (amber) and then the same metrics/output/boxes as `success` (load pages for `success` or `partial`). `RunsHistoryView`: filter option and chip for `partial`. `DocumentsView`: label and colour for `partial`.
- [ ] **Step 4: README.** Under "Use the application": the 10-minute limit for every parser, the 2-minute note, and what `Partial` means; in "Runs history", add `partial` to the statuses; in "Troubleshooting → A parser fails or appears to hang", the limit and that cloud jobs may still finish and bill.
- [ ] **Step 5: Run the frontend checks (tests, build, lint) and the backend tests; all pass.**
