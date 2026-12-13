# Parse time limits: design

Date: 2026-12-13. Status: approved (the user picked "Time limits" as described below).

## Why

A scanned PDF ran for more than 20 minutes and never finished. Only LiteParse
had a deadline (10 minutes). Docling, Azure and LlamaParse had none, so the
browser waited forever: LlamaParse's SDK polls for up to 2 hours by default,
Azure's poller has no limit, and Docling (OCR on every page, on the CPU) can
take as long as it takes. A stuck Docling run also holds the local-parser lock,
so a LiteParse run queued behind it waits too.

The people using ParseBench are choosing a parser. A run that never ends tells
them nothing; "it stopped at 10 minutes after 6 of 40 pages" tells them a lot.

## Goals

- No parse runs longer than 10 minutes (one limit for every parser).
- While a parse runs, the user sees how long it has been running, and after
  2 minutes a plain note says it is slow and why.
- Docling keeps the pages it finished when it hits the limit.

## Non-goals

- Background jobs, a Cancel button, or page-by-page progress (a later change).
- Cancelling the cloud job on the provider's side.

## Approaches

1. **Time limit inside each parser call (chosen).** Each SDK already has a
   setting: Docling `document_timeout`, Azure `poller.result(timeout=…)`,
   LlamaParse `parsing.parse(timeout=…)`, LiteParse `parse_timeout` (in place).
   Smallest change; fixes the bug.
2. Background jobs with polling and Cancel. Better long term, much larger
   (job table, polling endpoint, cancel semantics, a process per local parser
   so it can be killed). Not needed to fix this bug.
3. Run each parser in a child process and kill it at the deadline. Works for
   any parser, but Docling would reload its models on every run (minutes).

## Design

Backend (`backend/parser_runs.py`, `parsers/azure_parser.py`, `backend/main.py`):

- `PARSE_TIME_LIMIT_SECONDS = 600` replaces `LITEPARSE_TIMEOUT_SECONDS` and is
  used by every parser.
- **Docling:** the converter is built with `document_timeout` for PDF and image
  input (both use Docling's PDF pipeline; Office formats use a fast pipeline
  with no timeout option). When Docling reports a timeout error, the run
  returns its output with a note such as "Docling stopped at the 10-minute
  limit after 6 of 40 pages. The output covers those pages only." Docling
  checks the clock between page batches, so it can overrun by one batch.
- **LlamaParse:** `timeout=600`; its `PollingTimeoutError` becomes
  `ParserTimeout` ("…ParseBench stopped waiting. The job may still finish,
  and be billed, in LlamaCloud.").
- **Azure:** `analyze_layout(path, timeout=…)` raises `TimeoutError` when the
  poller is not done; that becomes `ParserTimeout` (same wording for Azure).
- New run status **`partial`**: stopped at the limit with output kept. The run
  is saved with its Markdown and boxes, and the note goes in the run's `error`
  field. The parse endpoint answers 200 with `status: "partial"` and
  `error: <note>`. Partial runs count as failures in parser stats (they did not
  finish), are never the "latest successful run" of a document, and get no
  Compare badges.

Frontend:

- `lib/elapsed.ts` (pure, tested): `formatElapsed(seconds)` ("0:42", "12:05"),
  `SLOW_PARSE_SECONDS = 120`, `PARSE_TIME_LIMIT_MINUTES = 10` (same as backend).
- Benchmark: the Run button reads "Parsing… 0:42"; after 2 minutes a note says
  "Still parsing after 2 minutes. Scanned pages need OCR, which is slow on a
  CPU. Every parser stops at 10 minutes; Docling keeps the pages it finished."
- Compare: a running card shows its elapsed time and the same note after
  2 minutes (`CompareEntry.startedAt`).
- `partial` shows as an amber "Partial" chip with the note, in Benchmark,
  Compare, Run detail (output and boxes still shown), Runs history (filter
  option) and Documents.

## Tests

Backend unit tests with fakes: Docling converter options, Docling partial note,
LlamaParse and Azure timeouts, the API saving and returning a partial run.
Frontend: `formatElapsed`, badges skip partial runs, saved partial runs load
as finished cards.
