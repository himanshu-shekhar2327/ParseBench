# Correctness signals and parser recommendation: design

Date: 2026-12-13. Status: draft for the user's approval.

## Why

ParseBench is for **people choosing a parser** for their own documents. Today
it shows what each parser returned, how fast, and how many boxes, but not
whether the text is right, and it leaves the decision to the user. "Most text"
is not "most correct".

This change answers two questions on the user's own documents:

1. **Where might the text be wrong?** Mark the places on the page where the
   parsers read different text, and the words a parser itself was unsure about.
2. **Which parser should I use for documents like this one?** A plain verdict
   with its reasons (agreement, speed, cost, tables), and a one-page report to
   share with the team.

## Goals

- Agreement colours on the page: each block of a parser's output is green
  (the other parsers read the same text there), amber (partly), red (they read
  different text, or different numbers), or grey (could not be checked).
- Click a block to see every parser's reading of that spot side by side.
- An agreement score per run (0-100%) that also drops when a parser misses text
  the others found.
- Low-confidence words highlighted, for parsers that report confidence (Azure
  per word; LiteParse per OCR'd line).
- Per document: document type (digital, scanned, mixed), a recommendation with
  reasons, an estimated cost per page, and a PDF report plus a "Copy summary"
  button.

## Non-goals

- Ground-truth scoring (the user typing the true values). Possible later; the
  existing `scripts/evaluate_fields.py` covers synthetic invoices.
- Chat over the parsed output (a later round, with Claude).
- Re-running parsers automatically; everything here reads saved runs.
- Exact billing. Costs are list-price estimates.

## Anti-goals

- Presenting agreement as accuracy. Parsers can agree on the same wrong text.
  Every place that shows a score or a verdict says so in one line.
- A verdict from two parsers that disagree. With two, ParseBench cannot tell
  which one is right and says so instead of picking.
- Extra paid calls. Nothing here calls a cloud parser.

## Approaches considered

**Where agreement is computed**

1. **Backend, from saved runs (chosen).** One Python module, unit-tested,
   reused by the recommendation and the PDF report. Compare already saves
   every run, so live comparisons can use it too.
2. Frontend only. No new API, but the report (backend) would need a second
   copy of the logic.

**How text is compared**

1. **Location-aware (chosen).** For each block, gather each other parser's text
   from the same area of the page and compare. Shows *where* parsers differ,
   which is what the user needs to check.
2. Whole-document text diff. Simpler and immune to box differences, but cannot
   point at a spot on the page.

**Report format**

1. **PDF built by the backend with reportlab (chosen; already a dependency)**,
   plus a "Copy summary" text for chat.
2. A printable HTML page (browser "Save as PDF"). Less work, but the user has
   to know to print it, and it looks different in each browser.

## Design

### 1. Box data changes (`backend/boxes.py`)

- `MAX_TEXT_CHARS` 300 → 5000, so block text is complete enough to compare.
  Runs saved before this change keep their 300-character block text; the
  agreement result marks such runs `truncated: true` and the UI says "Run this
  parser again for a full comparison."
- Docling table boxes get their text from the table's cells
  (`item.data.table_cells`, cell `text`, row by row). Today they are empty.
- Optional `confidence` (0-1) on a box: Azure word boxes (`word.confidence`);
  LiteParse line boxes and their word boxes (`TextItem.confidence`, which is
  `None` for native PDF text, so no key then). Docling and LlamaParse: none.
- Frontend `Box` type gains `confidence?: number`.

### 2. Agreement (`backend/agreement.py`, new)

Input: two or more saved runs of the **same document** (status `success`, or
`partial` for the pages it finished). Only runs with boxes take part; a run
without boxes (Office files, or LlamaParse when its tier returns no items) is
listed as "not compared" with the reason.

**Tokens.** Lowercase, Unicode NFKC, split on whitespace and punctuation,
except inside numbers: a number keeps its digits and decimal point, drops
thousands separators and currency signs (`$4,520.00` → `4520.00`). A token
containing a digit is a *number token*.

**Each parser's text at a place.** A parser's *units* are its boxes at its
finest level (word, line, else block). A unit belongs to a region when the
overlap is at least half of the unit's area, or (for block-level units larger
than the region) at least half of the region's area.

**Regions.** The regions of a run are its block-level boxes, on pages that
every compared run covers (a partial run covers only the pages it finished;
a run's pages are the pages it has boxes on).

**Per region, per other parser Q**, with P's tokens and Q's tokens in the
region as multisets:

- `missing` if Q has no tokens there;
- `disagree` if coverage (|P ∩ Q| / |P|) < 0.6, or a number token of P is not
  in Q;
- `agree` if coverage ≥ 0.9 and no number differs;
- `mixed` otherwise.

Region status: `unchecked` if P has fewer than 2 tokens there; `agree` if every
Q agrees; `disagree` if at least half of the Qs disagree or miss; else
`mixed`. Each non-agree region carries each parser's reading (its unit text
joined in reading order, top-to-bottom then left-to-right, at most 300
characters) and `numbers_differ`.

**Run score.** For each other run Q and each shared page, token-multiset F1
between P's page tokens and Q's page tokens; the run's `agreement` is the mean
over pages and Qs, as a fraction (0-1). F1 means a parser that misses text the
others found scores lower too.

**API.** `GET /api/agreement?runs=12,13,14` (2-4 run ids of one document;
400 otherwise, 404 for a missing run):

```json
{
  "document_id": "…",
  "runs": [
    {"run_id": 12, "parser_id": "azure", "agreement": 0.94, "compared_with": [13, 14],
     "truncated": false, "not_compared": null,
     "regions": [{"box_index": 3, "status": "disagree", "numbers_differ": true,
                  "readings": {"12": "Total 4,520.00", "13": "Total 4,620.00", "14": ""}}]}
  ],
  "note": "Agreement means the parsers read the same text, not that the text is right."
}
```

`box_index` indexes the run's own `boxes` list, so the frontend colours the
boxes it already has. `regions` lists every region, `agree` ones without
`readings`.

### 3. Document type (`backend/doctype.py`, new)

From the stored copy: for a PDF, count text-layer characters per page with
pypdfium2 (`page.get_textpage().count_chars()`); a page with none is scanned.
`digital` (no scanned pages), `scanned` (all), `mixed`. Images are `scanned`;
Office files are `digital`. Returns `{"type", "pages", "scanned_pages"}`.

### 4. Cost estimates (`backend/costs.py`, new)

One table, each with its source and the date it was checked; shown as
estimates ("≈") everywhere:

| Parser | Per page (USD) | Source |
|---|---|---|
| LiteParse | 0 (runs locally) | — |
| Docling | 0 (runs locally) | — |
| LlamaParse (fast tier) | 0.00125 | 1 credit/page; $1.25 per 1,000 credits on the Pro plan (LlamaIndex pricing page, checked 2026-12-13). The layout add-on may cost more. |
| Azure Document Intelligence (layout) | 0.01 | About $10 per 1,000 pages (unofficial Microsoft Q&A answer, checked 2026-12-13); Azure's own page is per region. |

The README says to edit `backend/costs.py` to match the user's plan.

### 5. Recommendation (`backend/recommend.py`, new)

`GET /api/documents/{id}/recommendation` uses each parser's latest run of the
document (same rule as the documents page: latest successful run; partial,
failed and timed-out latest runs are listed with their status) and returns:

- `doctype` (above);
- one row per parser: status, latency (and cold start), tables, agreement,
  low-confidence word count, estimated cost per page and for this document;
- `verdict`: `{parser_id, headline, reasons[], alternative}` or `null`;
- `caveats[]`.

Rules, in order:

1. Fewer than 2 successful runs → no verdict; "Run at least two parsers on
   this document to compare them."
2. Exactly 2 → no winner; say whether they agree (score ≥ 0.9) and, if they do,
   which one is cheaper/faster; otherwise "They disagree in N places. Run a
   third parser to see which one is right."
3. 3 or more → the best agreement wins; among parsers within 0.03 of the best,
   the cheapest wins, then the fastest (warm runs preferred). `alternative`
   names the best free (local) parser when the winner is a paid one and the
   free one is within 0.05, e.g. "LiteParse agrees almost as well (94%) and is
   free: pick it if cost matters."

Reasons are plain sentences from the numbers: agreement %, tables found,
time, cost per page, document type ("This PDF is scanned on all 9 pages, so
every parser had to read it with OCR."), and low-confidence words where known.
Caveat always present: "Agreement means the parsers read the same text, not
that the text is right. Check the red areas on the page."

### 6. Report

- `GET /api/documents/{id}/report.pdf`: one A4 page (a second if the table
  needs it), reportlab: title (file name), document facts and type, the
  verdict box (headline, reasons, alternative, caveat), the parser table
  (status, time, ≈cost/page, ≈cost for this document, tables, agreement,
  low-confidence words), and page 1 with the winning parser's blocks coloured
  by agreement (drawing reused from `backend/annotate.py`). Generated date in
  the footer.
- "Copy summary" button: the headline, reasons and table as plain text,
  built in the frontend from the recommendation JSON.

### 7. Screens

- **Box viewer** (`BoxViewer.tsx`): a third colour mode **Agreement** next to
  "By type / Black", shown only when agreement data is passed in; legend
  green/amber/red/grey. Clicking a coloured block shows the readings panel
  (each parser's text, numbers that differ in bold). A **Low confidence**
  toggle, shown only when the run has confidence values, outlines boxes below
  0.8 in red and states the count ("37 words under 80% confidence").
- **Compare** and **Saved comparison**: once 2+ runs are saved and finished,
  fetch `/api/agreement` and pass each card its regions; cards and the
  comparison table show "Agreement 94%". A failed save (no run id) leaves that
  card out with a note.
- **Document page**: a **Recommendation** card at the top (verdict or "why
  not", reasons, caveat, Download report, Copy summary); "How the parsers
  did" gains **Agreement** and **≈ Cost/page** columns; document type shown
  under the title.
- **Run detail**: Low confidence toggle only (agreement needs other runs).
- README: what agreement means and does not mean, low-confidence words, the
  recommendation rules in short, and where to edit costs.

## Constraints

- No schema change: confidence and longer text live inside the saved
  `boxes_gz`; agreement, document type and recommendation are computed on
  request (a document has at most 4 latest runs; 30 rendered pages).
- Old runs keep working: no `confidence` key means no toggle; truncated block
  text is flagged, not fixed.
- Tests use fakes and synthetic boxes; no parser models or API keys.

## Left to the builder

- Exact component structure and styling, following the existing Tailwind look.
- Reading-order sort details inside a region.
- Caching of agreement results (not needed at this size).
