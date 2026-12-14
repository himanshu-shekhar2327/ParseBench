"""Unit tests for backend.boxes: the normalised bounding-box format and the
per-parser mappers. Fixtures are plain SimpleNamespace objects shaped like each
SDK's response, so no parser or API key is needed."""

import unittest
from types import SimpleNamespace as ns

from backend.boxes import (
    azure_table_count,
    boxes_from_azure,
    boxes_from_docling,
    boxes_from_liteparse,
    boxes_from_llamaparse,
    count_markdown_tables,
    docling_table_count,
    levels_of,
    liteparse_table_count,
    llamaparse_table_count,
    make_box,
)


def coords(box):
    return (box["x0"], box["y0"], box["x1"], box["y1"])


def find(boxes, **match):
    return [b for b in boxes if all(b[k] == v for k, v in match.items())]


class MakeBoxTests(unittest.TestCase):
    def test_normalises_and_rounds(self):
        b = make_box(1, 61.2, 79.2, 306, 158.4, 612, 792, "text", "line", "Hello")
        self.assertEqual(coords(b), (0.1, 0.1, 0.5, 0.2))
        self.assertEqual((b["page"], b["kind"], b["level"], b["text"]), (1, "text", "line", "Hello"))

    def test_clamps_to_page(self):
        b = make_box(1, -10, -10, 700, 900, 612, 792, "text", "block", "x")
        self.assertEqual(coords(b), (0.0, 0.0, 1.0, 1.0))

    def test_drops_zero_area_and_bad_page_size(self):
        self.assertIsNone(make_box(1, 10, 10, 10, 50, 612, 792, "text", "line", "x"))
        self.assertIsNone(make_box(1, 0, 0, 5, 5, 0, 792, "text", "line", "x"))

    def test_drops_box_entirely_outside_page(self):
        self.assertIsNone(make_box(1, 700, 10, 800, 50, 612, 792, "text", "line", "x"))

    def test_truncates_text_and_handles_none(self):
        self.assertEqual(len(make_box(1, 0, 0, 5, 5, 10, 10, "text", "line", "a" * 500)["text"]), 500)
        self.assertEqual(make_box(1, 0, 0, 5, 5, 10, 10, "figure", "block", None)["text"], "")

    def test_keeps_text_up_to_5000_chars(self):
        box = make_box(1, 0, 0, 10, 10, 100, 100, "text", "block", "x" * 6000)
        self.assertEqual(len(box["text"]), 5000)

    def test_confidence_only_when_given(self):
        self.assertNotIn("confidence", make_box(1, 0, 0, 10, 10, 100, 100, "text", "word", "a"))
        box = make_box(1, 0, 0, 10, 10, 100, 100, "text", "word", "a", confidence=0.91234)
        self.assertEqual(box["confidence"], 0.9123)


class HelperTests(unittest.TestCase):
    def test_levels_of_orders_block_line_word(self):
        boxes = [{"level": "word"}, {"level": "block"}, {"level": "word"}]
        self.assertEqual(levels_of(boxes), ["block", "word"])

    def test_levels_of_empty(self):
        self.assertEqual(levels_of([]), [])

    def test_count_markdown_tables_pipe_and_html(self):
        md = "| a | b |\n|---|---|\n| 1 | 2 |\n\ntext\n\n<TABLE><tr><td>x</td></tr></table>"
        self.assertEqual(count_markdown_tables(md), 2)

    def test_count_markdown_tables_ignores_single_pipe_line(self):
        self.assertEqual(count_markdown_tables("| not a table |"), 0)
        self.assertEqual(count_markdown_tables(""), 0)


def lp_rect(x, y, w, h):
    return ns(x=x, y=y, width=w, height=h)


def lp_block(kind, bbox, text=None, lines=None):
    return ns(kind=kind, text=text, lines=lines, bbox=bbox)


def lp_item(text, x, y, w, h, words=(), confidence=None):
    return ns(text=text, x=x, y=y, width=w, height=h, words=list(words), confidence=confidence)


def lp_word(text, x, y, w, h):
    return ns(text=text, x=x, y=y, width=w, height=h)


def liteparse_fixture():
    page1 = ns(
        page_num=1, width=612, height=792,
        blocks=[lp_block("heading", lp_rect(61.2, 79.2, 244.8, 79.2), text="INVOICE")],
        text_items=[
            lp_item("INVOICE", 61.2, 79.2, 244.8, 79.2,
                    words=[lp_word("INVOICE", 61.2, 79.2, 122.4, 39.6)]),
        ],
    )
    page2 = ns(
        page_num=2, width=842, height=595, blocks=None,
        text_items=[lp_item("Total", 84.2, 59.5, 421, 59.5)],
    )
    return ns(pages=[page1, page2])


class LiteParseTests(unittest.TestCase):
    def test_blocks_lines_words_per_page_size(self):
        boxes = boxes_from_liteparse(liteparse_fixture())
        block = find(boxes, page=1, level="block")
        self.assertEqual(len(block), 1)
        self.assertEqual((block[0]["kind"], block[0]["text"], coords(block[0])),
                         ("title", "INVOICE", (0.1, 0.1, 0.5, 0.2)))
        line = find(boxes, page=1, level="line")
        self.assertEqual((line[0]["kind"], coords(line[0])), ("text", (0.1, 0.1, 0.5, 0.2)))
        word = find(boxes, page=1, level="word")
        self.assertEqual((word[0]["kind"], coords(word[0])), ("text", (0.1, 0.1, 0.3, 0.15)))
        page2 = find(boxes, page=2, level="line")
        self.assertEqual(coords(page2[0]), (0.1, 0.1, 0.6, 0.2))
        self.assertEqual(find(boxes, page=2, level="block"), [])

    def test_kind_mapping(self):
        r = lp_rect(10, 10, 100, 20)
        kinds = ["heading", "paragraph", "list_item", "table", "figure", "code", "grid_fallback"]
        page = ns(page_num=1, width=612, height=792, text_items=[],
                  blocks=[lp_block(k, r, text=k) for k in kinds])
        boxes = boxes_from_liteparse(ns(pages=[page]))
        self.assertEqual([b["kind"] for b in boxes],
                         ["title", "text", "list", "table", "figure", "text", "other"])

    def test_rule_and_bboxless_blocks_skipped_and_text_fallbacks(self):
        page = ns(page_num=1, width=612, height=792, text_items=[], blocks=[
            lp_block("rule", lp_rect(0, 100, 612, 1)),
            lp_block("paragraph", None, text="no box"),
            lp_block("code", lp_rect(10, 10, 100, 20), lines=["a = 1", "b = 2"]),
            lp_block("table", lp_rect(10, 40, 100, 20)),
        ])
        boxes = boxes_from_liteparse(ns(pages=[page]))
        self.assertEqual([b["text"] for b in boxes], ["a = 1\nb = 2", ""])

    def test_table_count(self):
        r = lp_rect(10, 10, 100, 20)
        page1 = ns(page_num=1, width=612, height=792, text_items=[],
                   blocks=[lp_block("table", r), lp_block("paragraph", r, text="x")])
        page2 = ns(page_num=2, width=612, height=792, text_items=[], blocks=[lp_block("table", r)])
        self.assertEqual(liteparse_table_count(ns(pages=[page1, page2])), 2)
        no_blocks = ns(pages=[ns(page_num=1, width=612, height=792, text_items=[], blocks=None)])
        self.assertIsNone(liteparse_table_count(no_blocks))

    def test_ocr_confidence_on_lines_and_words(self):
        page = ns(page_num=1, width=612, height=792, blocks=None, text_items=[
            lp_item("Total 12", 10, 10, 100, 20, confidence=0.62,
                    words=[lp_word("Total", 10, 10, 50, 20), lp_word("12", 70, 10, 40, 20)]),
            lp_item("native", 10, 40, 100, 20, words=[lp_word("native", 10, 40, 100, 20)]),
        ])
        boxes = boxes_from_liteparse(ns(pages=[page]))
        self.assertEqual([b.get("confidence") for b in boxes], [0.62, 0.62, 0.62, None, None])
        self.assertNotIn("confidence", boxes[3])


def dl_item(label, prov, text=None):
    return ns(label=label, prov=prov, text=text)


def dl_prov(page_no, l, t, r, b, origin):
    return ns(page_no=page_no, bbox=ns(l=l, t=t, r=r, b=b, coord_origin=origin))


class DoclingDoc:
    def __init__(self, items, pages, tables=()):
        self._items = items
        self.pages = pages
        self.tables = list(tables)

    def iterate_items(self, **kwargs):
        self.iterate_kwargs = kwargs
        for item in self._items:
            yield item, 0


def dl_pages():
    return {1: ns(size=ns(width=612, height=792)), 2: ns(size=ns(width=842, height=595))}


class DoclingTests(unittest.TestCase):
    def test_bottom_left_origin_converted(self):
        doc = DoclingDoc([dl_item("title", [dl_prov(1, 61.2, 712.8, 306, 633.6, "BOTTOMLEFT")], "INVOICE")],
                         dl_pages())
        boxes = boxes_from_docling(doc)
        self.assertEqual(len(boxes), 1)
        self.assertEqual((boxes[0]["kind"], boxes[0]["level"], boxes[0]["text"], coords(boxes[0])),
                         ("title", "block", "INVOICE", (0.1, 0.1, 0.5, 0.2)))

    def test_top_left_origin_and_enum_values(self):
        origin = ns(value="TOPLEFT")
        label = ns(value="section_header")
        doc = DoclingDoc([dl_item(label, [dl_prov(1, 61.2, 79.2, 306, 158.4, origin)], "Bill to")],
                         dl_pages())
        boxes = boxes_from_docling(doc)
        self.assertEqual((boxes[0]["kind"], coords(boxes[0])), ("title", (0.1, 0.1, 0.5, 0.2)))

    def test_two_pages_different_sizes(self):
        doc = DoclingDoc([
            dl_item("text", [dl_prov(1, 61.2, 712.8, 306, 633.6, "BOTTOMLEFT")], "a"),
            dl_item("text", [dl_prov(2, 84.2, 59.5, 505.2, 119, "TOPLEFT")], "b"),
        ], dl_pages())
        boxes = boxes_from_docling(doc)
        self.assertEqual(coords(find(boxes, page=1)[0]), (0.1, 0.1, 0.5, 0.2))
        self.assertEqual(coords(find(boxes, page=2)[0]), (0.1, 0.1, 0.6, 0.2))

    def test_label_mapping_and_table_count(self):
        labels = ["title", "section_header", "text", "paragraph", "caption", "footnote", "table",
                  "picture", "list_item", "page_header", "page_footer", "formula"]
        prov = lambda: [dl_prov(1, 10, 10, 100, 30, "TOPLEFT")]  # noqa: E731
        items = [dl_item(label, prov()) for label in labels]
        doc = DoclingDoc(items, dl_pages(), tables=[object(), object()])
        self.assertEqual([b["kind"] for b in boxes_from_docling(doc)], [
            "title", "title", "text", "text", "text", "text", "table",
            "figure", "list", "header_footer", "header_footer", "other"])
        self.assertTrue(all(b["text"] == "" for b in boxes_from_docling(doc)))
        self.assertEqual(docling_table_count(doc), 2)

    def test_asks_docling_for_header_footer_layer(self):
        doc = DoclingDoc([], dl_pages())
        boxes_from_docling(doc)
        layers = {str(getattr(layer, "value", layer)) for layer in doc.iterate_kwargs["included_content_layers"]}
        self.assertIn("furniture", layers)
        self.assertIn("body", layers)

    def test_table_text_from_cells(self):
        def cell(row, col, text):
            return ns(start_row_offset_idx=row, start_col_offset_idx=col, text=text)

        table = dl_item("table", [dl_prov(1, 10, 10, 100, 30, "TOPLEFT")])
        table.data = ns(table_cells=[cell(1, 0, "B"), cell(0, 1, "Qty"), cell(0, 0, "Item"), cell(1, 1, "2")])
        boxes = boxes_from_docling(DoclingDoc([table], dl_pages()))
        self.assertEqual(boxes[0]["text"], "Item Qty\nB 2")

    def test_multiple_prov_entries_and_missing_page(self):
        doc = DoclingDoc([
            dl_item("text", [dl_prov(1, 10, 10, 100, 30, "TOPLEFT"), dl_prov(2, 10, 10, 100, 30, "TOPLEFT")], "x"),
            dl_item("text", [dl_prov(9, 10, 10, 100, 30, "TOPLEFT")], "page 9 not in pages"),
        ], dl_pages())
        boxes = boxes_from_docling(doc)
        self.assertEqual([b["page"] for b in boxes], [1, 2])


def llp_bbox(x, y, w, h):
    return ns(x=x, y=y, w=w, h=h)


def llp_item(type_, bbox, value=None, md=None):
    return ns(type=type_, value=value, md=md, bbox=bbox)


def llamaparse_fixture():
    return ns(items=ns(pages=[
        ns(page_number=1, page_width=612, page_height=792, items=[
            llp_item("heading", [llp_bbox(61.2, 79.2, 244.8, 79.2)], value="INVOICE", md="# INVOICE"),
        ]),
        ns(page_number=2, page_width=842, page_height=595, items=[
            llp_item("table", [llp_bbox(84.2, 59.5, 421, 59.5), llp_bbox(84.2, 178.5, 421, 59.5)], md="|a|"),
        ]),
    ]))


class LlamaParseTests(unittest.TestCase):
    def test_items_to_blocks_per_page_size(self):
        boxes = boxes_from_llamaparse(llamaparse_fixture())
        title = find(boxes, page=1)
        self.assertEqual(len(title), 1)
        self.assertEqual((title[0]["kind"], title[0]["level"], title[0]["text"], coords(title[0])),
                         ("title", "block", "INVOICE", (0.1, 0.1, 0.5, 0.2)))
        tables = find(boxes, page=2)
        self.assertEqual([b["kind"] for b in tables], ["table", "table"])
        self.assertEqual(coords(tables[0]), (0.1, 0.1, 0.6, 0.2))
        self.assertEqual(tables[0]["text"], "|a|")

    def test_type_mapping(self):
        types = ["heading", "text", "table", "image", "list", "header", "footer", "code", "link"]
        page = ns(page_number=1, page_width=612, page_height=792,
                  items=[llp_item(t, [llp_bbox(10, 10, 100, 20)]) for t in types])
        boxes = boxes_from_llamaparse(ns(items=ns(pages=[page])))
        self.assertEqual([b["kind"] for b in boxes], [
            "title", "text", "table", "figure", "list", "header_footer", "header_footer", "other", "other"])
        self.assertTrue(all(b["text"] == "" for b in boxes))

    def test_failed_pages_and_missing_bbox_skipped(self):
        failed = ns(page_number=1, error="parse failed")
        no_bbox = ns(page_number=2, page_width=612, page_height=792, items=[llp_item("text", None, value="x")])
        self.assertEqual(boxes_from_llamaparse(ns(items=ns(pages=[failed, no_bbox]))), [])
        self.assertEqual(boxes_from_llamaparse(ns(items=None)), [])

    def test_table_count_items_then_markdown_fallback(self):
        self.assertEqual(llamaparse_table_count(llamaparse_fixture(), ""), 1)
        md = "| a | b |\n|---|---|\n| 1 | 2 |"
        self.assertEqual(llamaparse_table_count(ns(items=None), md), 1)


def az_region(page, polygon):
    return ns(page_number=page, polygon=polygon)


LINE_POLY = [0.85, 1.1, 4.25, 1.1, 4.25, 2.2, 0.85, 2.2]
WORD_POLY = [0.85, 1.1, 2.55, 1.1, 2.55, 1.65, 0.85, 1.65]


def azure_fixture():
    return ns(
        pages=[ns(page_number=1, width=8.5, height=11, unit="inch",
                  lines=[ns(content="INVOICE", polygon=LINE_POLY)],
                  words=[ns(content="INVOICE", polygon=WORD_POLY)])],
        paragraphs=[
            ns(role="title", content="INVOICE", bounding_regions=[az_region(1, LINE_POLY)]),
            ns(role=None, content="Bill to", bounding_regions=[az_region(1, [0.85, 3, 3, 3, 3, 3.5, 0.85, 3.5])]),
            ns(role="pageFooter", content="1", bounding_regions=[az_region(1, [4, 10, 4.5, 10, 4.5, 10.5, 4, 10.5])]),
        ],
        tables=None,
        figures=None,
    )


class AzureTests(unittest.TestCase):
    def test_paragraph_roles_lines_words(self):
        boxes = boxes_from_azure(azure_fixture())
        blocks = find(boxes, level="block")
        self.assertEqual([b["kind"] for b in blocks], ["title", "text", "header_footer"])
        self.assertEqual((blocks[0]["text"], coords(blocks[0])), ("INVOICE", (0.1, 0.1, 0.5, 0.2)))
        line = find(boxes, level="line")[0]
        self.assertEqual((line["kind"], coords(line)), ("text", (0.1, 0.1, 0.5, 0.2)))
        word = find(boxes, level="word")[0]
        self.assertEqual((word["kind"], coords(word)), ("text", (0.1, 0.1, 0.3, 0.15)))

    def test_role_mapping(self):
        roles = ["title", "sectionHeading", "pageHeader", "pageFooter", "pageNumber", "footnote", None]
        result = ns(pages=[ns(page_number=1, width=8.5, height=11, unit="inch", lines=[], words=[])],
                    paragraphs=[ns(role=r, content="x", bounding_regions=[az_region(1, LINE_POLY)]) for r in roles],
                    tables=None, figures=None)
        self.assertEqual([b["kind"] for b in boxes_from_azure(result)], [
            "title", "title", "header_footer", "header_footer", "header_footer", "other", "text"])

    def test_pixel_unit_image_page(self):
        result = ns(pages=[ns(page_number=1, width=1000, height=2000, unit="pixel",
                              lines=[ns(content="Total", polygon=[100, 200, 500, 200, 500, 400, 100, 400])],
                              words=None)],
                    paragraphs=None, tables=None, figures=None)
        boxes = boxes_from_azure(result)
        self.assertEqual(len(boxes), 1)
        self.assertEqual(coords(boxes[0]), (0.1, 0.1, 0.5, 0.2))

    def test_tables_and_figures(self):
        result = azure_fixture()
        result.paragraphs = None
        result.tables = [ns(row_count=3, column_count=2, bounding_regions=[az_region(1, LINE_POLY)])]
        result.figures = [
            ns(caption=ns(content="Figure 1: logo"), bounding_regions=[az_region(1, WORD_POLY)]),
            ns(caption=None, bounding_regions=[az_region(1, WORD_POLY)]),
        ]
        blocks = find(boxes_from_azure(result), level="block")
        self.assertEqual([(b["kind"], b["text"]) for b in blocks],
                         [("table", "Table 3×2"), ("figure", "Figure 1: logo"), ("figure", "")])
        self.assertEqual(azure_table_count(result), 1)
        self.assertEqual(azure_table_count(azure_fixture()), 0)

    def test_word_confidence(self):
        result = azure_fixture()
        result.pages[0].words = [ns(content="INVOICE", polygon=WORD_POLY, confidence=0.5)]
        result.pages[0].lines = [ns(content="INVOICE", polygon=LINE_POLY)]
        boxes = boxes_from_azure(result)
        self.assertEqual(find(boxes, level="word")[0]["confidence"], 0.5)
        self.assertTrue(all("confidence" not in b for b in boxes if b["level"] != "word"))

    def test_region_on_unknown_page_skipped(self):
        result = azure_fixture()
        result.paragraphs = [ns(role=None, content="x", bounding_regions=[az_region(5, LINE_POLY)])]
        self.assertEqual(find(boxes_from_azure(result), level="block"), [])


if __name__ == "__main__":
    unittest.main()
