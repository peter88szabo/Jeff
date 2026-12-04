"""Parseable word geometry, preserving Poppler's unmapped control glyphs."""
import gzip
import json
from html.parser import HTMLParser
from pathlib import Path


class WordGeometryParser(HTMLParser):
    def __init__(self, write):
        super().__init__(convert_charrefs=True)
        self.write = write
        self.page = None
        self.word = None
        self.text = []
        self.pages = 0
        self.words = 0
        self.line = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "page":
            self.pages += 1
            self.line = 0
            self.page = {"pdf_page": self.pages, "width_pt": float(attrs["width"]),
                         "height_pt": float(attrs["height"]), "words": [],
                         "word_columns": ["x_min", "y_min", "x_max", "y_max", "line", "text"]}
        elif tag == "line":
            self.line += 1
        elif tag == "word":
            self.word = [float(attrs[key]) for key in ("xmin", "ymin", "xmax", "ymax")]
            self.text = []

    def handle_data(self, data):
        if self.word is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "word" and self.word is not None:
            self.page["words"].append([*self.word, self.line, "".join(self.text)])
            self.words += 1
            self.word = None
        elif tag == "page" and self.page is not None:
            self.write(json.dumps(self.page, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
            self.page = None


def normalize_geometry(source, output, expected_pages=None):
    """Write compressed JSON pages atomically; retain the original XHTML."""
    source, output = Path(source), Path(output)
    temporary = output.with_name(output.name + ".tmp")
    opener = gzip.open if source.suffix == ".gz" else open
    try:
        with opener(source, "rt", encoding="utf-8") as inp, gzip.open(temporary, "wt", encoding="utf-8") as out:
            parser = WordGeometryParser(out.write)
            for chunk in iter(lambda: inp.read(65536), ""):
                parser.feed(chunk)
            parser.close()
            if parser.page is not None or parser.word is not None:
                raise ValueError("Incomplete word geometry document")
            if expected_pages is not None and parser.pages != expected_pages:
                raise ValueError(f"Geometry page count {parser.pages} != {expected_pages}")
        temporary.replace(output)
        return {"pages": parser.pages, "words": parser.words,
                "format": "gzip JSONL; one page per line; PDF point coordinates"}
    finally:
        temporary.unlink(missing_ok=True)
