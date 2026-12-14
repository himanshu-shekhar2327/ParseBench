# Runs history, Documents and Parsers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save every parse run, with a stored copy of its document, and turn
the Runs history, Documents and Parsers placeholder pages into working,
interactive pages.

**Architecture:**
- **Storage.** A standard-library SQLite store (`backend/history.py`) keeps
  documents (stored once, keyed by SHA-256) and runs. The run outputs
  (Markdown and boxes) go in a separate gzip table.
- **Saving.** `/api/parse` saves each run.
- **API.** A new router (`backend/library_api.py`) serves runs, documents,
  samples and parser status.
- **Frontend.** Three new page components use pure, node-tested helpers
  (`lib/library.ts`) and thin fetch wrappers (`lib/libraryApi.ts`). The
  Compare cards are extracted into a shared `ComparisonResults` component, so
  saved runs can be compared without re-running.

**Tech Stack:**
- Backend: FastAPI and Python 3.10 standard library (`sqlite3`, `gzip`,
  `hashlib`, `csv`, `statistics`, `importlib`), plus the existing
  pypdfium2/Pillow for thumbnails.
- Frontend: React 19, TypeScript, Tailwind v4, lucide-react.

**Spec:** `docs/superpowers/specs/2026-12-07-runs-documents-parsers-design.md`

## Global Constraints

- **Dependencies.** No new dependencies, backend or frontend.
- **API compatibility.**
  - Every API change is additive. Existing response fields are unchanged.
  - Error bodies keep `detail` as a string.
  - Failed parses add `run_id` beside `detail`.
- **Cloud parsers.**
  - Tests use fake parsers only.
  - Real checks run local parsers only, with `PARSEBENCH_DATA_DIR` pointing
    at a temporary folder, so the author's history isn't polluted.
  - Nothing ever runs a cloud parser automatically.
- **Data folder.**
  - Data lives in `data/` at the repo root, or in `PARSEBENCH_DATA_DIR`. A
    relative path is resolved from the repo root.
  - `.gitignore` covers `/data/` and `/data-demo/`.
- **Secrets.** The API never returns environment variable values, only
  their names (`missing_env`).
- **Honest numbers.**
  - Latency medians use successful runs with `cold_start` false only.
  - Box counts use the finest level, the same rule as the frontend's
    `finestCount`.
- **Placeholders.** Settings keeps its placeholder; the other three
  placeholders go.
- **Compare default selection.** Compare starts with only the local parsers
  ticked (LiteParse, Docling).
- **Backend tests:**
  `wsl.exe -e bash -lc 'cd /mnt/d/Learn-Parser && .venv/bin/python -m unittest discover -s tests -t .'`
- **Frontend checks:**
  `wsl.exe -e bash -lc 'source ~/.nvm/nvm.sh >/dev/null && cd /mnt/d/Learn-Parser/frontend && npm test && npm run build && npm run lint'`
- **TypeScript rules.**
  - `erasableSyntaxOnly` is on: no parameter properties and no enums.
  - Files imported by node tests import their siblings with an explicit
    `.ts` extension.
  - The react-hooks v7 lint rules apply: no synchronous `setState` in an
    effect body. Set state in async callbacks, or reset it by remounting
    with `key`.
- **Git.**
  - Run git with Windows Git Bash in `D:\Learn-Parser`; run tests and builds
    through WSL.
  - Commit on `feature/runs-documents-parsers` only. Never push.
  - End every commit message with
    `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Documents.** No client documents. Samples come from `documents/`
  (arXiv and synthetic invoices).

## Review Focus

1. **Parallel saves from Compare.** Compare sends requests at once, so two
   runs can save at the same moment. Both must be saved, with no "database
   is locked". Test: Task 1, `test_concurrent_record_run`.
2. **A stored copy deleted by hand** from `data/documents/`. The file, pages
   and thumbnail endpoints must return a 404 with a clear message, not a 500.
   Test: Task 3, `test_missing_stored_copy_is_404`.
3. **Non-ASCII filenames,** such as `facture été.pdf`. "Download original"
   must work, with the filename sent RFC 5987-encoded. Test: Task 3,
   `test_download_non_ascii_filename`.
4. **Local time near midnight.** "Today" and "Yesterday" follow the user's
   local date, not UTC. Test: Task 5, `formatRunTime uses the local date`.
5. **A run deleted while open elsewhere.** Opening it gives "This run no
   longer exists" instead of a crash. Test: Task 5,
   `getRun maps 404 to ApiError` (the UI branch is in Task 7).

---

### Task 1: History store

**Files:**
- Create: `backend/history.py`
- Modify: `backend/boxes.py` (add `finest_level_count`)
- Modify: `.gitignore` (add `/data/` and `/data-demo/` under "Local document corpus")
- Create: `tests/test_history.py`
- Modify: `tests/__init__.py`. It sets `os.environ["PARSEBENCH_DATA_DIR"]` to a
  `tempfile.mkdtemp()` folder, removed with `atexit`, so no test can ever
  write to the real `data/`.

**Interfaces:**
- Produces, in `backend/boxes.py`:
  `finest_level_count(boxes: list[dict]) -> tuple[str | None, int]`. It
  returns the most detailed level present (word > line > block) and how many
  boxes are at that level; `(None, 0)` when there are no boxes.
- Produces, in `backend/history.py`. All functions open their own connection,
  writes hold a module lock, and the schema is created on first use per data
  folder.

```python
def data_dir() -> Path                      # env PARSEBENCH_DATA_DIR (relative → PROJECT_ROOT) else PROJECT_ROOT/"data"; created if missing
def store_document(path: Path, filename: str, extension: str) -> str
    # sha256 of bytes = id; copies to data_dir()/documents/<id><ext> if absent;
    # insert or update (filename := latest, last_run_at := now); page_count: PDF via pypdfium2, image 1, else None
def record_run(document_id: str, filename: str, parser_id: str, parser_name: str, *,
               status: str,                  # "success" | "failed" | "timeout"
               error: str | None, latency_seconds: float | None, cold_start: bool,
               markdown: str, boxes: list[dict], boxes_note: str | None,
               table_count: int | None) -> int
def list_runs(*, q: str | None = None, parser: str | None = None, status: str | None = None,
              document: str | None = None, sort: str = "created_at", order: str = "desc",
              limit: int = 50, offset: int = 0) -> tuple[list[dict], int]   # (RunSummary list, total)
def get_run(run_id: int) -> dict | None     # RunDetail, see below
def delete_run(run_id: int) -> bool         # also deletes the document + stored file when it was its last run
def list_documents(*, q: str | None = None, format: str | None = None) -> tuple[list[dict], int]  # (DocumentSummary list, total_bytes of all stored docs)
def get_document(document_id: str) -> dict | None   # DocumentSummary + "runs": [RunSummary] newest first
def document_path(document_id: str) -> Path | None  # stored copy path if the row exists (file may be missing)
def delete_document(document_id: str) -> bool       # rows (runs cascade) + stored file
def parser_stats() -> dict[str, dict]       # parser_id -> {runs, successes, failures, median_warm_latency_seconds, last_run_at}
def runs_csv(**filters) -> str              # same filters as list_runs (no paging); header = RunSummary keys
```

- **RunSummary keys, in this order:** `id, created_at, document_id, filename,
  extension, parser_id, parser_name, status, error, latency_seconds,
  cold_start, output_characters, table_count, box_count, box_level`.
  `created_at` is UTC ISO 8601 with seconds, e.g. `2026-12-07T10:42:05+00:00`.
- **Sorting.** `sort` accepts `created_at | latency | boxes`, and anything
  else raises `ValueError`. `order` accepts `asc | desc`. Ties break on `id`
  in the same direction. `limit` is clamped to 1..200.
- **`q`** is a case-insensitive substring match on the run's `filename`.
- **RunDetail** is shaped like the frontend `ParseResult`:
  - all the RunSummary keys;
  - `run_id` (= id), `format` (= extension), `input_bytes` (the document's
    size), `output_bytes`, `output_markdown`, `boxes`, `box_levels` (in
    block/line/word order), `boxes_note`.
- **DocumentSummary keys:** `id, filename, extension, size_bytes, page_count,
  created_at, last_run_at, run_count, parser_ids` (distinct, sorted).

- [ ] **Step 1: Write the failing tests** in `tests/test_history.py`. Each test
  sets its own temporary data folder with `mock.patch.dict(os.environ,
  {"PARSEBENCH_DATA_DIR": tmp})`. The files come from `tests.helpers` (a
  1-page PDF from `pdf_bytes([(612, 792)])` written to a temp path). Tests:
  - `test_finest_level_count`: `[block×2, line×3]` → `("line", 3)`;
    `[]` → `(None, 0)`.
  - `test_store_document_dedupes_by_content`:
    - the same bytes stored as `a.pdf`, then `b.pdf` → the same id, which is
      the 64-character hex SHA-256;
    - `data_dir()/documents/<id>.pdf` exists, with the same bytes;
    - `get_document(id)["filename"] == "b.pdf"`;
    - `page_count == 1`.
  - `test_record_and_get_run_round_trip`:
    - Markdown `"# Hi"` plus 2 block and 3 word boxes gives a RunDetail with
      `output_markdown == "# Hi"`, `boxes` equal to the input,
      `box_count == 3`, `box_level == "word"`, `box_levels == ["block",
      "word"]`, `output_characters == 4`, `run_id == id`, `format == ".pdf"`;
    - `get_run(999)` is `None`.
  - `test_list_runs_filters_sort_and_paging`: 5 runs across 2 parsers and 2
    statuses check:
    - `parser=`, `status=`, `document=` and `q="B.P"` (case-insensitive)
      each give the expected ids;
    - `sort="latency", order="asc"` gives ascending latencies;
    - `limit=2, offset=2` gives the 3rd and 4th newest, with `total == 5`;
    - `sort="nope"` raises `ValueError`.
  - `test_delete_last_run_removes_document`: two runs on one document;
    deleting one keeps the document, and deleting the second removes the
    document row and the stored file. `delete_run(999)` is `False`.
  - `test_delete_document_removes_runs_and_file`.
  - `test_parser_stats_excludes_cold_and_failed_from_median`: warm latencies
    1.0 and 3.0, a cold 100.0 and a failed run give `runs == 4`,
    `successes == 3`, `failures == 1`, `median_warm_latency_seconds == 2.0`.
  - `test_runs_csv_has_header_and_rows`: the first line equals the
    RunSummary keys joined by commas, followed by one row per run.
  - `test_concurrent_record_run` (Review Focus 1): 2 threads × 20
    `record_run` calls → `list_runs(limit=200)[1] == 40`, with no exception.
- [ ] **Step 2: Run the tests and confirm they fail.** Command:
  `… -m unittest tests.test_history -v`. Expected: ERROR on
  `ModuleNotFoundError: backend.history` / ImportError for
  `finest_level_count`.
- [ ] **Step 3: Implement `finest_level_count`, `backend/history.py`, the
  `.gitignore` lines and `tests/__init__.py`.**
  - Use `PRAGMA foreign_keys=ON` on every connection, and set WAL mode once.
  - Use a separate `run_outputs` table holding `gzip.compress(...)` of
    Markdown and of `json.dumps(boxes)`, so list queries never read the
    blobs.
  - `PROJECT_ROOT` is `Path(__file__).resolve().parents[1]`.
- [ ] **Step 4: Run the tests and confirm they pass.** Command:
  `… -m unittest tests.test_history -v`. Expected: OK (10 tests). Then run
  the full backend suite: OK.
- [ ] **Step 5: Commit**:
  `git add backend/history.py backend/boxes.py .gitignore tests/__init__.py tests/test_history.py`,
  then `git commit -m "feat(backend): SQLite history store for runs and documents"`
  (with the trailer).

### Task 2: Save every run from `/api/parse`

**Files:**
- Modify: `backend/main.py`, the `parse_document` endpoint, CORS and imports
- Modify: `tests/test_api.py`

**Interfaces:**
- Consumes (Task 1): `history.store_document` and `history.record_run`.
- Produces:
  - The success JSON gains `"run_id": int | None` and
    `"document_id": str | None`.
  - A parser error returns `JSONResponse(502, {"detail": <same text as
    today>, "run_id": int | None})`.
  - A timeout returns `JSONResponse(504, {"detail": <same text>, "run_id": int
    | None})`.
  - CORS `allow_methods` becomes `["GET", "POST", "DELETE"]`.
  - New helper in `main.py`:
    `_save_run(temp_path: Path, filename: str, extension: str, parser_id: str, *, status: str, error: str | None, latency_seconds: float | None, output: dict | None, boxes: list, boxes_note: str | None) -> tuple[int | None, str | None]`.
    - It returns `(run_id, document_id)`.
    - It catches every exception, logs it with `logging.exception`, and
      returns `(None, None)`.
    - The caller runs it through `run_in_threadpool` before the temp file is
      deleted.
    - Failed runs pass `output=None`, and are saved with Markdown `""`, boxes
      `[]` and `latency_seconds=None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_api.py`, in a new
  class `RunSavingTests`. Its `setUp` points `PARSEBENCH_DATA_DIR` at a fresh
  temp folder. Tests:
  - `test_success_is_saved`: after `POST /api/parse/liteparse` with the fake
    output, `body["run_id"]` is an int, `body["document_id"]` has 64
    characters, and `history.get_run(run_id)["output_markdown"] == "# Hi"`.
  - `test_parser_error_is_saved_as_failed`: a broken fake gives 502 with
    `detail == "RuntimeError: boom"` and an int `run_id`. The saved run has
    `status == "failed"`, `error == "RuntimeError: boom"` and
    `latency_seconds is None`.
  - `test_timeout_is_saved_as_timeout`: 504 and a saved `status ==
    "timeout"`.
  - `test_rejected_requests_are_not_saved`: an unknown parser (404), `.exe`
    (415), an empty file (400), and over 20 MB (413, via patching
    `main.MAX_FILE_BYTES` to 10) each leave `history.list_runs()[1] == 0`.
  - `test_save_failure_still_returns_result`: with
    `mock.patch("backend.history.record_run", side_effect=OSError("disk
    full"))`, the response is 200 with the Markdown and `run_id is None`.
  - `test_same_file_two_names_one_document`: `a.pdf` then `b.pdf` with the
    same bytes give the same `document_id` and different `run_id`s.
  - `test_cors_allows_delete`: `OPTIONS /api/runs/1` with `Origin:
    http://localhost:5173` and `Access-Control-Request-Method: DELETE` gives
    200 and `"DELETE"` in `access-control-allow-methods`.
- [ ] **Step 2: Run the tests and confirm they fail.** Command:
  `… -m unittest tests.test_api -v`. Expected: the new tests FAIL with a
  `KeyError: 'run_id'`, a missing key, and a 400 on the CORS preflight. The
  existing tests still pass.
- [ ] **Step 3: Implement the saving in `parse_document`** as described in
  Interfaces. `status` is `"timeout"` for `parser_runs.ParserTimeout` and
  `"failed"` for any other parser exception. Error text is redacted exactly
  as today, before it is saved.
- [ ] **Step 4: Run the full backend suite and confirm it passes.** Expected:
  OK. The existing `ParseEndpointTests` are unchanged and still pass.
- [ ] **Step 5: Commit**:
  `git commit -m "feat(backend): save every parse run with its document"`.

### Task 3: Runs and documents API

**Files:**
- Create: `backend/library_api.py` (`router = APIRouter(prefix="/api")`)
- Modify: `backend/main.py` (`app.include_router(library_api.router)`)
- Modify: `backend/pages.py` (add `render_thumbnail`)
- Create: `tests/test_library_api.py`

**Interfaces:**
- Consumes: the `history.*` functions (Task 1), plus `pages.render_pages`,
  `PAGEABLE_EXTENSIONS` and `UNSUPPORTED_MESSAGE`.
- Produces: `pages.render_thumbnail(path: Path, long_side_px: int = 320, jpeg_quality: int = 80) -> bytes`.
  It returns a JPEG of page 1 and raises `UnsupportedPagesFormat` for other
  formats.
- Endpoints. Declare `/runs/export.csv` before `/runs/{run_id}`.

| Endpoint | Behaviour |
|---|---|
| `GET /api/runs` | Query params `q, parser, status, document, sort, order, limit, offset`. Returns `{"runs": [...], "total": n}`. A bad `sort` or `order` gives 400 with `"Unknown sort."`. |
| `GET /api/runs/export.csv` | The same filters. Returns `text/csv; charset=utf-8` with `Content-Disposition: attachment; filename="parsebench-runs.csv"`. |
| `GET /api/runs/{run_id}` | The RunDetail, or 404 `"Run not found."`. |
| `DELETE /api/runs/{run_id}` | 204, or 404. |
| `GET /api/documents` | Query params `q, format`. Returns `{"documents": [...], "total_bytes": n}`. |
| `GET /api/documents/{id}` | The document with its runs, or 404 `"Document not found."`. |
| `GET /api/documents/{id}/file` | A `FileResponse` with `filename=<document filename>`. If the row is missing: 404 `"Document not found."`. If the stored file is missing: 404 `"The stored copy of this document is missing."`. |
| `GET /api/documents/{id}/pages` | The `render_pages` result, via the threadpool. A format with no pages gives 415 `UNSUPPORTED_MESSAGE`; a missing document or file gives 404, as above; a render failure gives 422, as in `/api/pages`. |
| `GET /api/documents/{id}/thumbnail` | `Response(media_type="image/jpeg")`, with 415, 404 and 422 as for pages. |
| `DELETE /api/documents/{id}` | 204, or 404. |

- [ ] **Step 1: Write the failing tests** in `tests/test_library_api.py`. Use a
  temp data folder and seed data through `history.store_document` and
  `record_run` directly, with no parsing. Tests:
  - `test_list_runs_and_filters`: two runs with different parsers; filtering
    `parser=docling` gives 1 run and `total` 1. `sort=bogus` gives 400.
  - `test_run_detail_and_delete`: GET returns `output_markdown` and `boxes`;
    DELETE gives 204; a second GET gives 404 with `detail == "Run not
    found."`.
  - `test_export_csv_route_not_captured_by_id`: `GET /api/runs/export.csv`
    gives 200 with content-type starting `text/csv`; the header row starts
    `id,created_at,document_id`.
  - `test_documents_list_and_detail`: `total_bytes` equals the PDF size, and
    the detail has `runs` of length 2, newest first.
  - `test_document_file_and_pages_and_thumbnail`:
    - the file bytes equal the original;
    - pages give `page_count == 1`;
    - the thumbnail's content type is `image/jpeg`, its bytes start
      `b"\xff\xd8"`, and Pillow opens it with `max(size) == 320`.
  - `test_docx_pages_and_thumbnail_are_415`: store `b"PK fake"` as `.docx`.
  - `test_missing_stored_copy_is_404` (Review Focus 2): unlink the stored
    file; file, pages and thumbnail each give 404 with `detail == "The
    stored copy of this document is missing."`.
  - `test_download_non_ascii_filename` (Review Focus 3): store as `facture
    été.pdf`; the download gives 200, and its `content-disposition` contains
    `filename*=utf-8''facture%20%C3%A9t%C3%A9.pdf`.
  - `test_delete_document`: 204; then the detail gives 404 and the stored
    file is gone.
- [ ] **Step 2: Run the tests and confirm they fail.** Command:
  `… -m unittest tests.test_library_api -v`. Expected: 404s from the routes
  that don't exist yet, and an ImportError for `render_thumbnail`.
- [ ] **Step 3: Implement `render_thumbnail`, the router, and the
  `include_router` call.**
- [ ] **Step 4: Run the full backend suite and confirm it passes.** Expected:
  OK.
- [ ] **Step 5: Commit**:
  `git commit -m "feat(backend): runs and documents API with thumbnails"`.

### Task 4: Samples and parser status API

**Files:**
- Create: `backend/samples.py`
- Modify: `backend/library_api.py`, adding the samples routes
- Modify: `backend/main.py`, which extends `PARSERS` and `GET /api/parsers`
- Create: `tests/test_samples_parsers.py`

**Interfaces:**
- Produces, in `backend/samples.py`:
  - `SAMPLES_DIR = PROJECT_ROOT / "documents"` and
    `MANIFEST = PROJECT_ROOT / "results" / "benchmark_manifest.csv"`. Both
    are module constants, so tests patch them.
  - `list_samples() -> list[dict]` returns keys `path` (POSIX, relative to
    `SAMPLES_DIR`), `filename`, `extension`, `size_bytes`, `category` (from
    the manifest's `relative_path` → `category`; `None` when unlisted),
    `document_id` (the SHA-256 of the bytes) and `in_library`
    (`history.get_document(id) is not None`).
    - Only files with an extension some parser supports are listed.
    - The list is sorted by path.
    - A missing `SAMPLES_DIR` gives `[]`.
  - `sample_path(relative: str) -> Path` resolves under `SAMPLES_DIR`. It
    raises `ValueError("Not a sample document.")` if the resolved path is
    outside the folder or is not a file.
- Endpoints:
  - `GET /api/samples` returns `{"samples": [...]}`.
  - `GET /api/samples/file?path=…` returns a `FileResponse`, or 400 with the
    `ValueError` text.
- **Each entry in `PARSERS` gains:**
  - `box_levels`: liteparse `["block","line","word"]`, docling `["block"]`,
    llamaparse `["block"]`, azure `["block","line","word"]`;
  - `required_env`: liteparse `[]`, docling `[]`, llamaparse
    `["LLAMA_CLOUD_API_KEY"]`, azure
    `["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT",
    "AZURE_DOCUMENT_INTELLIGENCE_KEY"]`;
  - `module`: `"liteparse"`, `"docling"`, `"llama_cloud"`, `"azure.ai.documentintelligence"`.
- **`GET /api/parsers` builds each entry fresh** from the existing fields
  plus:
  - `box_levels`;
  - `missing_env`: the names in `required_env` whose `os.environ.get` value
    is empty;
  - `configured`: true when `missing_env` is empty and
    `importlib.util.find_spec(module)` is not None (wrap the call in `try`,
    since a missing parent package raises);
  - `stats`: `history.parser_stats().get(id)`, or zeros and nulls.

  `required_env` and `module` are not in the response.

- [ ] **Step 1: Write the failing tests:**
  - `test_list_samples_with_category_and_library_flag`:
    - set up a temp `SAMPLES_DIR` with `digital_pdf/a.pdf` and `notes.xyz`,
      and a temp manifest row `DOC-1,digital_pdf/a.pdf,.pdf,research_pdf,1`;
    - the listing holds one entry, with `path == "digital_pdf/a.pdf"`,
      `category == "research_pdf"` and `in_library is False`;
    - after `history.store_document` of the same file, `in_library is True`.
  - `test_sample_file_download` gives 200 with the same bytes.
  - `test_sample_path_traversal_rejected`: `path=../.env` and
    `path=/etc/passwd` each give 400 with `detail == "Not a sample
    document."`.
  - `test_parsers_configured_follows_env`:
    - with `mock.patch.dict(os.environ, {"LLAMA_CLOUD_API_KEY": "secret-123",
      "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT": "", ...})`, llamaparse has
      `missing_env == []` and Azure lists both names;
    - `"secret-123"` appears nowhere in `response.text`;
    - liteparse `box_levels == ["block","line","word"]`.
  - `test_parsers_include_stats`: after recording one warm successful
    LiteParse run at 0.5 s, its `stats` has `runs == 1` and
    `median_warm_latency_seconds == 0.5`, and Docling's `stats["runs"] ==
    0`.
- [ ] **Step 2: Run the tests and confirm they fail.** Command:
  `… -m unittest tests.test_samples_parsers -v`. Expected: ImportError for
  `backend.samples`, and a missing `missing_env` key.
- [ ] **Step 3: Implement** `samples.py`, the routes and the `/api/parsers`
  extension.
- [ ] **Step 4: Run the full backend suite and confirm it passes.**
  Expected: OK.
- [ ] **Step 5: Commit**:
  `git commit -m "feat(backend): sample documents and parser status API"`.

### Task 5: Frontend data layer

**Files:**
- Modify: `frontend/src/lib/api.ts`. Add `ApiError`, `readJson`, and the
  `ParseResult` fields `run_id?: number | null` and
  `document_id?: string | null`. `postFile` uses `readJson`.
- Create: `frontend/src/lib/library.ts` (types and pure helpers; only type
  imports, plus `isPageable` from `./api.ts`)
- Create: `frontend/src/lib/libraryApi.ts` (fetch wrappers)
- Modify: `frontend/src/lib/parsers.ts` (add `defaultCompareSelection`)
- Create: `frontend/tests/library.test.ts`, `frontend/tests/api.test.ts`

**Interfaces:**
- In `api.ts`:
  - `class ApiError extends Error { status: number; runId: number | null }`.
    The constructor is `(message: string, status: number, runId: number |
    null = null)`, with the fields assigned in the body because of
    erasableSyntaxOnly.
  - `export async function readJson<T>(response: Response): Promise<T>`. On a
    non-OK response it throws
    `new ApiError(detail string or "Request failed (HTTP n)", status, run_id ?? null)`.
    A 204 resolves to `undefined as T`.
- In `library.ts`, the types mirror Tasks 1, 3 and 4 exactly:

```ts
export type RunStatus = 'success' | 'failed' | 'timeout'
export type RunSummary = { id: number; created_at: string; document_id: string; filename: string; extension: string;
  parser_id: string; parser_name: string; status: RunStatus; error: string | null; latency_seconds: number | null;
  cold_start: boolean; output_characters: number; table_count: number | null; box_count: number; box_level: BoxLevel | null }
export type SavedRun = Omit<ParseResult, 'latency_seconds' | 'status' | 'error'> & RunSummary & { run_id: number }
export type DocumentSummary = { id: string; filename: string; extension: string; size_bytes: number; page_count: number | null;
  created_at: string; last_run_at: string; run_count: number; parser_ids: string[] }
export type DocumentDetail = DocumentSummary & { runs: RunSummary[] }
export type SampleDocument = { path: string; filename: string; extension: string; size_bytes: number;
  category: string | null; document_id: string; in_library: boolean }
export type ParserStats = { runs: number; successes: number; failures: number; median_warm_latency_seconds: number | null; last_run_at: string | null }
export type ParserStatus = { id: string; name: string; type: 'local' | 'cloud'; supported_formats: string[];
  box_levels: BoxLevel[]; configured: boolean; missing_env: string[]; stats: ParserStats }
export type RunQuery = { q?: string; parser?: string; status?: string; document?: string;
  sort?: 'created_at' | 'latency' | 'boxes'; order?: 'asc' | 'desc'; limit?: number; offset?: number }

export function runsQueryString(query: RunQuery): string        // keys in RunQuery order, empty/undefined omitted, no leading "?"
export function compareSelectionProblem(runs: RunSummary[]): string | null
  // null when 2–4 runs share one document_id; else exactly: "Select at least 2 runs." | "Select at most 4 runs." | "Pick runs of the same document."
export function latestRunPerParser(runs: RunSummary[], parserIds: string[]): { parserId: string; latest: RunSummary | null; runCount: number }[]
  // one row per parserIds entry, in that order; latest = newest *successful* run (by created_at, then id)
export function formatRunTime(iso: string, now: Date): string
  // local time, 24h, zero-padded: "Today 10:42" | "Yesterday 18:05" | "3 Dec 10:42" (same year) | "3 Dec 2025"
export function formatMatrix(parsers: Pick<ParserStatus, 'id' | 'supported_formats'>[]): { format: string; parserIds: string[]; boxes: boolean }[]
  // every format any parser supports; sorted by parserIds.length desc, then format asc; boxes = isPageable(`x${format}`)
export function toCompareEntry(run: SavedRun, label: string): CompareEntry
  // key `run-${run.id}`, parserId, label; success → status 'done' + result (run as ParseResult); else 'failed' + error
```

- In `libraryApi.ts`. Every call goes through `readJson`.
  - `listRuns(query)`, `getRun(id): Promise<SavedRun>`, `deleteRun(id)`,
    `runsCsvUrl(query): string`.
  - `listDocuments(q?, format?)`, `getDocument(id)`, `deleteDocument(id)`,
    `documentPages(id): Promise<PagesResult>`, `thumbnailUrl(id): string`.
  - `documentFile(id, filename): Promise<File>` fetches `/file` and builds a
    `File` from the blob with that name.
  - `listSamples()`, `sampleFile(sample): Promise<File>`,
    `listParsers(): Promise<ParserStatus[]>`.
- In `parsers.ts`: `defaultCompareSelection(): Set<ParserId>` returns the ids
  whose `execution === 'local'`.
- `CompareEntry` in `boxes.ts` gains optional `key?: string` and
  `label?: string`. `computeBadges` keys its result by
  `entry.key ?? entry.parserId`.

- [ ] **Step 1: Write the failing tests:**
  - `tests/library.test.ts`:
    - `runsQueryString omits empty values and keeps order`: `{q:'inv',
      parser:'', status:'failed', sort:'latency', order:'asc', limit:50,
      offset:100}` gives
      `"q=inv&status=failed&sort=latency&order=asc&limit=50&offset=100"`.
    - `compareSelectionProblem explains each rule`: 1 run, 5 runs, 2 runs
      from 2 documents, and 2 runs from 1 document give the three exact
      messages, then `null`.
    - `latestRunPerParser picks newest successful run`: LiteParse has
      success at t1, success at t3 and failed at t4 → latest is t3 and
      `runCount` is 3. Docling has none → `latest` null and `runCount` 0.
      The rows come back in the given `parserIds` order.
    - `formatRunTime uses the local date` (Review Focus 4): `now = new
      Date(2026, 11, 7, 0, 30)`.
      - `new Date(2026, 11, 7, 0, 5).toISOString()` gives `"Today 00:05"`.
      - `new Date(2026, 11, 6, 23, 55)` gives `"Yesterday 23:55"`.
      - `new Date(2026, 11, 3, 10, 42)` gives `"3 Dec 10:42"`.
      - `new Date(2025, 11, 3, 10, 42)` gives `"3 Dec 2025"`.
    - `formatMatrix sorts by support then name`: for parsers A: [.pdf,.docx],
      B: [.pdf,.html], the rows are `.pdf` (A,B, boxes true), `.docx` (A,
      boxes false), `.html` (B, boxes false).
    - `toCompareEntry maps success and failure`.
    - `computeBadges keys by entry key`: two done entries of the same parser
      with keys `run-1` and `run-2` and different latencies → `fastest` goes
      only to the faster key. This test goes in `tests/boxes.test.ts`.
    - `defaultCompareSelection is local parsers only`:
      `['docling','liteparse']` once sorted.
  - `tests/api.test.ts`. Stub `globalThis.fetch` and restore it after each
    test.
    - `parseFile failure carries run_id`: a 502 with `{detail:'RuntimeError:
      boom', run_id:12}` rejects with an `ApiError` whose message is
      `'RuntimeError: boom'`, status 502, runId 12.
    - `getRun maps 404 to ApiError` (Review Focus 5): a 404 with
      `{detail:'Run not found.'}` gives an `ApiError` with status 404.
    - `readJson resolves 204 to undefined`.
- [ ] **Step 2: Run `npm test` and confirm it fails.** Expected: FAIL with
  `does not provide an export named ...` for `library.ts`, `libraryApi.ts`
  and `ApiError`.
- [ ] **Step 3: Implement** the four modules.
- [ ] **Step 4: Run the frontend checks and confirm they pass.** Command: the
  full frontend check (`npm test && npm run build && npm run lint`).
  Expected: all pass. Existing callers of `computeBadges` are unchanged,
  because live entries have no `key`.
- [ ] **Step 5: Commit**:
  `git commit -m "feat(frontend): data layer for runs, documents, samples and parsers"`.

### Task 6: Shared comparison component and Compare changes

**Files:**
- Create: `frontend/src/components/ComparisonResults.tsx`
- Modify: `frontend/src/components/CompareView.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes (Task 5): `CompareEntry` with `key` and `label`,
  `computeBadges`, `defaultCompareSelection`, and
  `ParseResult.run_id`/`document_id`.
- Produces: the `ComparisonResults` component.

```ts
type ComparisonResultsProps = {
  title: string                 // file name shown in the header and the PNG footer
  entries: CompareEntry[]       // cards render in this order, keyed by entry.key ?? entry.parserId
  pages: PagesResult | null
  pagesError: string
  pageable: boolean
  onOpenRun?: (runId: number) => void   // when set and entry.result?.run_id exists, the card shows "Saved · View run"
}
```

- What moves into `ComparisonResults` unchanged from `CompareView`:
  - the page state, the page navigator, the PNG export and its state;
  - `ParserCard`, `StatusChip`, `BadgeChips`;
  - the comparison table.

  It renders `entry.label` under the parser name when it is present. The
  parent resets the page state by remounting the component with
  `key={run.id}`.
- `CompareView` props become
  `{ file, onSelectFile, onClearFile, selected: Set<ParserId>, onSelectedChange: (next: Set<ParserId>) => void, onOpenRun: (runId: number) => void }`.
  It keeps the running, scheduling and page-fetching logic, and renders
  `<ComparisonResults key={current.id} … />`.
- `App` holds
  `const [compareSelection, setCompareSelection] = useState(defaultCompareSelection)`.
  This keeps the selection when you leave and return, and starts with local
  parsers only.

- [ ] **Step 1: Write the failing test.** None at component level, since
  there is no React test setup. The behaviour that can be tested (keyed
  badges, the local default) was tested in Task 5. Record a ruling in the
  ledger.
- [ ] **Step 2: Extract the component** and lift the selection into App.
- [ ] **Step 3: Run the frontend checks and confirm they pass.** Expected:
  `npm test` passes, the build succeeds and lint is clean.
- [ ] **Step 4: Smoke check against the running dev servers:**
  `curl -s http://localhost:5173/src/components/ComparisonResults.tsx` gives
  200 (Vite compiles the module). Then restart the backend and run one
  LiteParse request with a temp `PARSEBENCH_DATA_DIR`; the response has
  `run_id`.
- [ ] **Step 5: Commit**:
  `git commit -m "refactor(frontend): shared comparison results; Compare defaults to local parsers"`.

### Task 7: Runs history page

**Files:**
- Create: `frontend/src/components/RunsHistoryView.tsx`
- Create: `frontend/src/components/RunDetail.tsx`
- Create: `frontend/src/components/SavedComparison.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `libraryApi` (Task 5), `ComparisonResults` (Task 6),
  `BoxViewer`, `finestCountLabel`, `formatRunTime`,
  `compareSelectionProblem` and `toCompareEntry`.
- Produces:
  - `SavedComparison` with props `{ runIds: number[]; documentId: string; onBack: () => void; onOpenRun: (id: number) => void }`.
    - It fetches the runs with `getRun` in parallel, and the pages with
      `documentPages` when the document is pageable.
    - Card labels are `formatRunTime(run.created_at, new Date())`.
    - Task 8 reuses it.
  - `RunDetail` with props `{ runId: number; onBack: () => void; onRunAgain: (file: File, parserId: string) => void; onOpenInCompare: (file: File) => void; onDeleted: () => void }`.
  - `RunsHistoryView` with props `{ openRunId: number | null; onOpenRunChange: (id: number | null) => void; onRunAgain; onOpenInCompare }`.
- App gains:
  - `openInBenchmark(file: File, parserId?: string)`: select the file, set
    the parser if one is given, go to Benchmark.
  - `openInCompare(file: File)`.
  - `openRun(id: number)`: set `openRunId` and go to Runs history.
  - Under the Benchmark result metrics: "Saved to history · View" when
    `result.run_id` is set; "Not saved (history store error, see backend
    log)" when it is `null`.
  - On a Benchmark error whose `ApiError.runId` is set: "Saved to history ·
    View".
- Behaviour (spec 7.4):
  - Search is debounced by 250 ms, plus the parser and status filters.
  - Clicking the When, Time or Boxes headers sorts; clicking again flips the
    order.
  - "Load more" appends the next 50.
  - Rows have checkboxes. "Compare selected" is disabled with the
    `compareSelectionProblem` text as its title and hint.
  - Delete selected uses `window.confirm`.
  - Export CSV is a link to `runsCsvUrl(currentQuery)`.
  - The empty state has a button to Benchmark.
  - `RunDetail`:
    - metrics, then "Parsed output" (Markdown in a `<pre>`, with Copy and
      Download `.md`) and "Bounding boxes" (`BoxViewer` with
      `documentPages`) tabs;
    - a failed run shows its error;
    - Run again calls `documentFile` and then `onRunAgain(file,
      parser_id)`;
    - Open in Compare;
    - Delete asks for confirmation and then calls `onDeleted`;
    - when `getRun` throws an `ApiError` with status 404, it shows "This run
      no longer exists. It may have been deleted." with a Back button.

- [ ] **Step 1: Write the failing test.** None at component level; the pure
  pieces were covered in Task 5. Record a ruling.
- [ ] **Step 2: Implement** the three components and the App wiring. Replace
  the Runs history placeholder.
- [ ] **Step 3: Run the frontend checks and confirm they pass.** Expected:
  pass, with lint clean.
- [ ] **Step 4: Real check.** Use a temp data folder and the backend on port
  8015, with local parsers only. Through the API the UI uses:
  - run LiteParse and Docling on `documents/digital_pdf/synthetic_invoice.pdf`;
  - `GET /api/runs` gives 2 runs;
  - restart the server: still 2;
  - `GET /api/runs/{id}` has boxes;
  - `GET /api/documents/{id}/pages` gives 1 page;
  - `DELETE` one run gives 204.
- [ ] **Step 5: Commit**: `git commit -m "feat(frontend): runs history page"`.

### Task 8: Documents page

**Files:**
- Create: `frontend/src/components/DocumentsView.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `listDocuments`, `getDocument`, `deleteDocument`,
  `documentFile`, `thumbnailUrl`, `listSamples`, `sampleFile`,
  `latestRunPerParser`, `formatRunTime`, `SavedComparison` (Task 7),
  `PARSERS` colours, `formatBytes` and `isPageable`.
- Produces: `DocumentsView` with props
  `{ onRun: (file: File) => void; onCompare: (file: File) => void; onOpenRun: (id: number) => void }`.
- Behaviour (spec 7.5):
  - **Header.** It shows "N documents · X stored" (using `total_bytes`),
    debounced search, a format filter, and an Upload button: a hidden
    `<input type=file>` that calls `onRun(file)`.
  - **Cards.**
    - A thumbnail `<img loading="lazy">` for pageable formats, or a format
      tile otherwise.
    - Name, format, and pages or size.
    - The run count, and parser dots in `PARSERS` order (filled when the id
      is in `parser_ids`, with the parser names as the title).
    - Run and Compare buttons call `documentFile`, then the callback.
    - The ⋯ menu offers Download original (a link to `/file`) and Delete
      (`window.confirm` stating the run count).
  - **Detail.**
    - A header with a larger thumbnail.
    - "How the parsers did", built from `latestRunPerParser(runs,
      PARSERS.map(p => p.id))`. Rows show time (with the first-run mark),
      finest boxes, tables, characters and run count. Parsers that haven't
      run show "Not run".
    - "Compare latest runs" opens `SavedComparison` with the latest
      successful run ids, enabled when there are at least 2.
    - The full run list; each row calls `onOpenRun`.
  - **Samples.** The section shows `listSamples().filter(s =>
    !s.in_library)`, with Run and Compare buttons via `sampleFile`. It is
    hidden when empty.
  - **Empty library.** "No documents yet. Run a parser and the document
    will be kept here." The samples section stays visible.
- [ ] **Step 1: Write the failing test.** None at component level; the pure
  pieces were covered in Task 5. Record a ruling.
- [ ] **Step 2: Implement** `DocumentsView` and replace the Documents
  placeholder.
- [ ] **Step 3: Run the frontend checks and confirm they pass.**
- [ ] **Step 4: Real check** with the temp data folder:
  - `GET /api/documents` lists the invoice with `run_count` 2;
  - the thumbnail gives 200 `image/jpeg`;
  - `GET /api/samples` lists at least 30 entries, and the invoice PDF has
    `in_library` true.
- [ ] **Step 5: Commit**: `git commit -m "feat(frontend): documents library page"`.

### Task 9: Parsers page, README and final checks

**Files:**
- Create: `frontend/src/components/ParsersView.tsx`
- Modify: `frontend/src/App.tsx`. Replace the Parsers placeholder and
  remove the three dead placeholder strings; Settings keeps its own.
- Modify: `README.md`

**Interfaces:**
- Consumes: `listParsers`, `formatMatrix`, the `PARSERS` colours,
  `BenchmarkSummary` (App passes `benchmarkSummary` as a prop), and
  `isPageable`.
- Produces: `ParsersView` with props
  `{ benchmark: BenchmarkSummary | null; onTry: (parserId: string) => void }`.
  `onTry` sets the parser and goes to Benchmark.
- Behaviour (spec 7.6):
  - **Cards.**
    - Local · Free, or Cloud · Uses credits.
    - "✓ Ready"; "✕ Not configured: set <names>" when `missing_env` is not
      empty; otherwise, when `configured` is false, "✕ Not installed (Python
      package missing)".
    - Box levels.
    - "Your runs: n · ok · failed".
    - "Median (warm): x s", or "No warm runs yet".
    - "Batch benchmark: median x s · n docs" from the benchmark metric with
      the same `parser_id`; hidden when absent.
    - A "Try it on Benchmark" button.
  - **Format matrix.**
    - Hovering a row highlights the parsers that support that format, and
      shows the boxes note ("Boxes ✓" or "No boxes").
    - Clicking a parser header pins a highlight of its formats; clicking
      again clears it.
- **README:**
  - a "Runs history, documents and parsers" section;
  - where data lives (`data/`, git-ignored) and how to clear it;
  - the demo history command:
    `PARSEBENCH_DATA_DIR=data-demo .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`;
  - the new endpoints added to the API list;
  - the project structure updated.

- [ ] **Step 1: Write the failing test.** None at component level;
  `formatMatrix` was covered in Task 5. Record a ruling.
- [ ] **Step 2: Implement** `ParsersView`, the App wiring and the README.
- [ ] **Step 3: Run the full backend suite and the frontend checks, and
  confirm they pass.** Expected: all pass.
- [ ] **Step 4: Real check.** `GET /api/parsers` shows liteparse and docling
  `configured: true`, and no value of any `.env` key appears in the
  response. (Grep the response for the first 6 characters of each key read
  from `.env` inside the check script, and never print the keys.)
- [ ] **Step 5: Commit**:
  `git commit -m "feat(frontend): parsers page; README for history and demo data"`.
- [ ] **Step 6: Restart the author's dev backend** (default `data/`) so the
  running app serves the new endpoints. Confirm `GET /api/runs` gives 200.

### Task 10: Bounding-box downloads (spec section 10)

**Files:**
- Create: `backend/annotate.py`
- Modify: `backend/pages.py`. Extract
  `page_images(path: Path, max_pages: int, long_side_px: int) -> tuple[list[Image.Image], int]`,
  which returns the images and the total page count. `render_pages` uses it,
  with unchanged output.
- Modify: `backend/library_api.py` (the annotated endpoint)
- Modify: `frontend/src/lib/library.ts` (`annotatedQuery`),
  `frontend/src/lib/libraryApi.ts` (`annotatedUrl`),
  `frontend/src/lib/exportImage.ts` (the style parameter) and
  `frontend/src/components/BoxViewer.tsx` (the colour switch, the download
  menu and the `runId` prop)
- Modify: the callers that pass `runId`: `App.tsx`, `RunDetail.tsx` and
  `ComparisonResults.tsx`
- Create: `tests/test_annotate.py`. Extend `frontend/tests/library.test.ts`.

**Interfaces:**
- In `backend/annotate.py`:
  - `KIND_COLORS` is the same hex values as `frontend/src/lib/boxes.ts`
    `KIND_COLORS`.
  - `draw_boxes(image: Image.Image, boxes: list[dict], style: str) -> Image.Image`
    returns a new RGB image.
    - `"black"`: a `(0, 0, 0)` outline with no fill, of width
      `max(2, round(max(image.size) / 800))`.
    - `"kind"`: an outline in the kind colour plus a 12 % alpha fill.
  - `annotated_zip(path: Path, boxes: list[dict], style: str, max_pages: int = 100) -> bytes`
    holds entries `page_0001.png` and `page_0001_bbox.png` per page, at the
    archive root.
  - `annotated_pdf(path: Path, boxes: list[dict], style: str, max_pages: int = 100) -> bytes`
    is one PDF page per rendered page (Pillow `save_all`).
- `GET /api/runs/{run_id}/annotated` takes these query parameters:
  - `format` (`zip|pdf`, required) and `style` (`black|kind`, default
    `black`);
  - `level` (`block|line|word`; the default is the run's coarsest level);
  - `hide` (comma-separated kinds).

  It draws only the boxes at that level whose kind is not hidden, rendering
  through the threadpool.
  - Responses: `application/zip` or `application/pdf`, with
    `Content-Disposition: attachment` and the filename
    `<stem>-<parser_id>-bbox.<ext>`.
  - Errors: 404 `"Run not found."` or the missing-copy message from Task 3;
    415 `UNSUPPORTED_MESSAGE`; 400 `"Unknown format."`, `"Unknown style."` or
    `"Unknown level."`.
- In `library.ts`:
  `annotatedQuery(opts: { format: 'zip' | 'pdf'; style: 'black' | 'kind'; level: BoxLevel | null; hidden: BoxKind[] }): string`.
  Keys come in the order `format, style, level, hide`. `level` is omitted
  when null. `hide` is in `KIND_ORDER` order and omitted when empty.
- In `libraryApi.ts`: `annotatedUrl(runId: number, opts): string`.
- In `exportImage.ts`:
  `exportPagePng(page, boxes, filename, style: 'kind' | 'black' = 'kind')`.
- `BoxViewer` gains the optional prop `runId?: number | null`.
  - It holds `boxStyle: 'kind' | 'black'` state (default `'kind'`).
  - The SVG overlay draws black outlines with no fill in black mode.
  - Download becomes a small menu: This page (PNG), always available; All
    pages (ZIP) and All pages (PDF), shown only when `runId` is set, as links
    to `annotatedUrl`.
  - When the document has more than 100 pages, the menu notes "First 100
    pages."

- [ ] **Step 1: Write the failing tests:**
  - `tests/test_annotate.py`:
    - `test_draw_black_outline`: a 200×200 white image and the box
      `(0.25, 0.25, 0.75, 0.75)` → pixel `(50, 100)` is `(0, 0, 0)` and pixel
      `(100, 100)` is `(255, 255, 255)`.
    - `test_draw_kind_uses_kind_colour`: a `table` box → the edge pixel is
      `#10b981`.
    - `test_zip_names_match_deliverable`: a 2-page PDF →
      `sorted(namelist)` is `page_0001.png`, `page_0001_bbox.png`,
      `page_0002.png`, `page_0002_bbox.png`.
    - `test_pdf_has_one_page_per_page`: `len(pypdfium2.PdfDocument(bytes)) == 2`.
    - `test_endpoint_zip_filters_level_and_kinds`:
      - seed a run with a `block` box and a `word` box in different places;
      - `?format=zip&level=word` → the `_bbox` image is black at the word
        box's edge and white at the block box's edge;
      - `?format=zip&level=word&hide=text` (the word box is `text`) → no
        black at the word edge either;
      - the header is `attachment; filename="a-liteparse-bbox.zip"`.
    - `test_endpoint_errors`: an unknown run → 404; a DOCX run → 415;
      `format=gif` → 400 `"Unknown format."`; `style=red` → 400; a missing
      stored copy → 404.
  - `frontend/tests/library.test.ts`:
    `annotatedQuery orders keys and kinds`. With `{format:'zip',
    style:'black', level:'word', hidden:['other','title']}`, the result is
    `"format=zip&style=black&level=word&hide=title,other"`. With
    `level:null` and `hidden:[]`, it is `"format=pdf&style=kind"`.
- [ ] **Step 2: Run the tests and confirm they fail:**
  `… -m unittest tests.test_annotate -v` and `npm test`. Expected:
  ImportError for `backend.annotate`, and a missing `annotatedQuery` export.
- [ ] **Step 3: Implement** the backend, the helpers and the `BoxViewer`
  changes, and pass `runId` from the three callers.
- [ ] **Step 4: Run the full backend suite and the frontend checks, and
  confirm they pass.** Then do a real check with a temp data folder: run
  LiteParse on `synthetic_invoice.pdf`, then download the ZIP and the PDF;
  the ZIP has 2 entries and the PDF has 1 page. Save the `_bbox` PNG to the
  scratchpad and look at it.
- [ ] **Step 5: Commit**:
  `git commit -m "feat: bounding-box downloads (black style, all pages as ZIP or PDF)"`.

