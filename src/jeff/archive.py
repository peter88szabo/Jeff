"""Lossless source archive, searchable pages, and explicitly unreviewed candidates.

This module does NOT infer a reaction, unit, exponent, or measured value from text.
The inventory is a queue for scientific curation, not a numerical dataset.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import unicodedata
import zlib
from pathlib import Path
from .geometry import normalize_geometry

SCHEMA_VERSION = 1
CAPTION = re.compile(r"^\s*(Table|Figure)\s+([IVXLCDM]+-[A-Z]+-\d+)\.\s*(.*)")
YEAR = re.compile(r"\(((?:18|19|20)\d{2}[a-z]?)\)")
CATEGORIES = {
    "kinetics": r"rate coeff|rate constant|arrhenius|kinetic|fall.off",
    "equilibrium": r"equilibrium|dissociation constant",
    "henry": r"henry",
    "physical_properties": r"vapor pressure|vapour pressure|boiling|melting|density|refractive|solub",
    "thermochemistry": r"enthalp|entropy|heat capacity|heat.*combustion|bond.*energ|thermochem",
    "spectroscopy": r"cross.section|spectrum|spectra|absorption|wavelength",
    "photochemistry": r"quantum yield|photoly|photodiss|photodecomp",
    "products_and_mechanisms": r"product|branching|mechanism|yield|→|↔",
    "isotope_effects": r"isotop|deuter",
    "environmental": r"emission|budget|concentration|flux|deposition|ambient",
    "lifetimes": r"lifetime|residence time",
    "structure_activity": r"structure.activity|SAR|group.additiv|correlation",
    "molecular_structures": r"structure|SMILES|isomer",
}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def sha256_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def connect(path, *, readonly=False):
    path = Path(path)
    if readonly:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, SCHEMA_VERSION):
        con.close()
        raise ValueError(f"Unsupported database schema {version}")
    if not readonly:
        con.executescript(Path(__file__).with_name("schema.sql").read_text())
    return con


def read_pages(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as stream:
        text = stream.read()
    pages = text.split("\f")
    # Poppler emits a trailing delimiter; do not strip the initial blank page.
    if pages[-1] == "":
        pages.pop()
    return pages


def bibliography_entries(pages, start, end, source_id):
    """Split hanging-indent references, keeping cross-page entries intact."""
    entries, lines, first_page, last_page = [], [], None, None

    def finish():
        if not lines:
            return
        raw = "\n".join(lines)
        year = YEAR.search(raw)
        author = lines[0].split(",")[0].strip()
        digest = hashlib.sha256(raw.encode()).hexdigest()[:16]
        entries.append({
            "id": f"{source_id}:ref:{digest}", "source_id": source_id,
            "first_author": author, "year_label": year.group(1) if year else None,
            "raw_text": raw, "pdf_page_start": first_page, "pdf_page_end": last_page,
        })

    for number in range(start, end + 1):
        for line in pages[number - 1].splitlines():
            stripped = line.strip()
            if (not stripped or stripped == "References" or stripped.isdigit()
                    or re.match(r"^References\s+\d+$", stripped)
                    or re.match(r"^\d+\s+References$", stripped)
                    or re.match(r"^\d+\s+Mechanisms of Atmospheric", stripped)):
                continue
            # The book uses a hanging indent. A citation's authors may extend
            # across lines and its year may be on a subsequent page.
            if line == line.lstrip() and stripped[0].isalpha():
                finish()
                lines, first_page = [], number
            if not lines:
                first_page = number
            lines.append(line)
            last_page = number
    finish()
    return entries


def classify(text):
    text = unicodedata.normalize("NFKC", text)
    return [key for key, pattern in CATEGORIES.items() if re.search(pattern, text, re.I)] or ["other"]


def inventory_items(pages, metadata):
    source_id = metadata["id"]
    bib_start, bib_end = metadata["bibliography_pdf_pages"]
    appendix_start, appendix_end = metadata["appendix_pdf_pages"]
    for number, body in enumerate(pages, 1):
        lines = body.splitlines()
        for i, line in enumerate(lines):
            match = CAPTION.match(line)
            if match:
                kind, label, title = match.groups()
                # This is deliberately a page excerpt, not an asserted table
                # boundary; captions can sit above or below the actual object.
                yield {
                    "id": f"{source_id}:{kind.lower()}:{number}:{i+1}",
                    "source_id": source_id, "pdf_page": number,
                    "line_start": i + 1, "line_end": len(lines),
                    "kind": kind.lower(), "label": label,
                    "caption": " ".join(lines[i:min(i+3, len(lines))]).strip(),
                    "categories_json": dumps(classify(" ".join(lines[i:i+4]))),
                    "context_zlib": zlib.compress(body.encode(), 9),
                }
            # Preserve numerical prose, equations, and table rows alike. This
            # catches values outside numbered tables without fabricating units.
            if number <= metadata["content_last_pdf_page"] and re.search(r"\d", line) and line.strip():
                context = "\n".join(lines[max(0, i-1):i+2])
                yield {
                    "id": f"{source_id}:numeric:{number}:{i+1}",
                    "source_id": source_id, "pdf_page": number,
                    "line_start": max(1, i), "line_end": min(len(lines), i+2),
                    "kind": "numeric_text", "label": None, "caption": line.strip(),
                    "categories_json": dumps(classify(context)),
                    "context_zlib": zlib.compress(context.encode(), 9),
                }
        if appendix_start <= number <= appendix_end:
            yield {
                "id": f"{source_id}:structures:{number}", "source_id": source_id,
                "pdf_page": number, "line_start": 1, "line_end": max(1, len(lines)),
                "kind": "structure_page", "label": None,
                "caption": f"Structure appendix, PDF page {number}",
                "categories_json": dumps(["molecular_structures"]),
                "context_zlib": zlib.compress(body.encode(), 9),
            }


def gzip_copy(source, target):
    if Path(source).resolve() == Path(target).resolve():
        return
    with Path(source).open("rb") as inp, Path(target).open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as out:
            shutil.copyfileobj(inp, out)


def ingest(pdf, manifest, db, raw_dir, layout=None, bbox=None):
    metadata = json.loads(Path(manifest).read_text())
    source_id = metadata["id"]
    pdf, raw_dir = Path(pdf).resolve(), Path(raw_dir).resolve() / source_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    checksum = sha256_file(pdf)
    with connect(db) as con:
        old = con.execute("SELECT pdf_sha256 FROM sources WHERE id=?", (source_id,)).fetchone()
        if old:
            if old[0] != checksum:
                raise ValueError("This source ID already identifies a different PDF")
            return stats(con)
        archived_pdf = raw_dir / "source.pdf"
        if archived_pdf != pdf:
            if archived_pdf.exists() and sha256_file(archived_pdf) != checksum:
                raise ValueError("Refusing to overwrite an unrelated source.pdf")
            if not archived_pdf.exists():
                shutil.copyfile(pdf, archived_pdf)
        if layout is None:
            layout = raw_dir / "layout.txt"
            subprocess.run(["pdftotext", "-layout", str(archived_pdf), str(layout)], check=True)
        pages = read_pages(layout)
        if len(pages) != metadata["expected_pdf_pages"]:
            raise ValueError(f"Page count mismatch: {len(pages)} vs {metadata['expected_pdf_pages']}")
        compressed_layout = raw_dir / "layout.txt.gz"
        if str(layout).endswith(".gz"):
            if Path(layout).resolve() != compressed_layout:
                shutil.copyfile(layout, compressed_layout)
        else:
            gzip_copy(layout, compressed_layout)
        if bbox is None:
            bbox = raw_dir / "words.xhtml"
            subprocess.run(["pdftotext", "-bbox-layout", str(archived_pdf), str(bbox)], check=True)
        compressed_bbox = raw_dir / "words.xhtml.gz"
        if str(bbox).endswith(".gz"):
            if Path(bbox).resolve() != compressed_bbox:
                shutil.copyfile(bbox, compressed_bbox)
        else:
            gzip_copy(bbox, compressed_bbox)
        normalized_bbox = raw_dir / "words.jsonl.gz"
        geometry = normalize_geometry(compressed_bbox, normalized_bbox, len(pages))
        metadata["archive"] = {
            "pdf_sha256": checksum, "layout_sha256": sha256_file(compressed_layout),
            "word_geometry_sha256": sha256_file(compressed_bbox),
            "normalized_geometry_sha256": sha256_file(normalized_bbox),
            "normalized_geometry": geometry,
            "extraction_tool": subprocess.run(["pdftotext", "-v"], capture_output=True, text=True).stderr.strip(),
            "geometry_format": "Poppler bbox-layout XHTML, PDF point coordinates",
        }
        con.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?)", (
            source_id, metadata["title"], metadata["year"], metadata.get("doi"),
            checksum, str(archived_pdf), len(pages), dumps(metadata)))
        for n, body in enumerate(pages, 1):
            flags = []
            if len(body.strip()) < 50:
                flags.append("little_text_verify_visual_content")
            if "\ufffd" in body or any(ord(c) < 32 and c not in "\n\t\r" for c in body):
                flags.append("unmapped_glyphs_verify_pdf")
            printed = str(n - metadata["printed_page_offset"]) if n > metadata["printed_page_offset"] else None
            con.execute("""INSERT INTO pages
                (source_id,pdf_page,printed_page,text_zlib,text_sha256,character_count,flags_json)
                VALUES (?,?,?,?,?,?,?)""", (
                source_id, n, printed, zlib.compress(body.encode(), 9),
                hashlib.sha256(body.encode()).hexdigest(), len(body), dumps(flags)))
            con.execute("INSERT INTO pages_fts VALUES (?,?,?)", (source_id, n, body))
        entries = bibliography_entries(pages, *metadata["bibliography_pdf_pages"], source_id)
        entries.append({
            "id": f"{source_id}:book", "source_id": source_id, "first_author": "Calvert",
            "year_label": "2011", "raw_text": f"{'; '.join(metadata['authors'])} (2011). {metadata['title']}. Oxford University Press. DOI: {metadata['doi']}",
            "pdf_page_start": 4, "pdf_page_end": 5,
        })
        con.executemany("""INSERT INTO bibliography
            (id,source_id,first_author,year_label,raw_text,pdf_page_start,pdf_page_end)
            VALUES (:id,:source_id,:first_author,:year_label,:raw_text,:pdf_page_start,:pdf_page_end)""", entries)
        con.executemany("""INSERT INTO inventory
            (id,source_id,pdf_page,line_start,line_end,kind,label,caption,categories_json,context_zlib)
            VALUES (:id,:source_id,:pdf_page,:line_start,:line_end,:kind,:label,:caption,:categories_json,:context_zlib)""",
            inventory_items(pages, metadata))
        (raw_dir / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
        return stats(con)


def stats(con):
    result = {}
    for table in ["sources", "pages", "bibliography", "species", "reactions", "channels", "observations", "issues"]:
        result[table] = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    result["inventory"] = dict(con.execute("SELECT kind, count(*) FROM inventory GROUP BY kind"))
    result["observation_kinds"] = dict(con.execute("SELECT kind,count(*) FROM observations GROUP BY kind"))
    result["review_status"] = dict(con.execute("SELECT review_status,count(*) FROM observations GROUP BY review_status"))
    return result
