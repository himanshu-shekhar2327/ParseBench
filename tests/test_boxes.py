"""Unit tests for backend.boxes: the normalised bounding-box format and the
per-parser mappers. Fixtures are plain SimpleNamespace objects shaped like each
SDK's response, so no parser or API key is needed."""

import unittest
from types import SimpleNamespace as ns

from backend.boxes import (
    boxes_from_docling,
    boxes_from_liteparse,
    count_markdown_tables,
    docling_table_count,
    levels_of,
    liteparse_table_count,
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
        self.assertEqual(len(make_box(1, 0, 0, 5, 5, 10, 10, "text", "line", "a" * 500)["text"]), 300)
        self.assertEqual(make_box(1, 0, 0, 5, 5, 10, 10, "figure", "block", None)["text"], "")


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


def lp_item(text, x, y, w, h, words=()):
    return ns(text=text, x=x, y=y, width=w, height=h, words=list(words))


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

    def test_multiple_prov_entries_and_missing_page(self):
        doc = DoclingDoc([
            dl_item("text", [dl_prov(1, 10, 10, 100, 30, "TOPLEFT"), dl_prov(2, 10, 10, 100, 30, "TOPLEFT")], "x"),
            dl_item("text", [dl_prov(9, 10, 10, 100, 30, "TOPLEFT")], "page 9 not in pages"),
        ], dl_pages())
        boxes = boxes_from_docling(doc)
        self.assertEqual([b["page"] for b in boxes], [1, 2])


if __name__ == "__main__":
    unittest.main()
