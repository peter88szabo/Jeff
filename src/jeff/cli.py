"""Maintenance CLI for the source archive; the primary user interface is Rust."""
import argparse
import json
import sqlite3
import sys
import zlib
from pathlib import Path

from .archive import connect, ingest, stats
from .data import REACTION_TYPES, export_ml, import_records, reaction_results


def parser():
    p = argparse.ArgumentParser(description="Jeff chemistry archive tools")
    p.add_argument("--db", default="data/processed/jeff.sqlite")
    sub = p.add_subparsers(dest="command", required=True)
    archive = sub.add_parser("ingest")
    archive.add_argument("pdf")
    archive.add_argument("--manifest", default="data/sources/calvert2011.json")
    archive.add_argument("--raw-dir", default="data/raw")
    archive.add_argument("--layout")
    archive.add_argument("--bbox")
    load = sub.add_parser("import")
    load.add_argument("jsonl")
    sub.add_parser("stats")
    rates = sub.add_parser("rates")
    rates.add_argument("reactant")
    rates.add_argument("--with", dest="other")
    rates.add_argument("--temperature", type=float)
    rates.add_argument("--reaction-type", choices=REACTION_TYPES, default="all")
    search = sub.add_parser("search")
    search.add_argument("query", help="SQLite FTS5 search expression")
    search.add_argument("--limit", type=int, default=20)
    page = sub.add_parser("page")
    page.add_argument("number", type=int)
    page.add_argument("--source", default="calvert2011")
    inv = sub.add_parser("inventory")
    inv.add_argument("--kind", choices=["table", "figure", "numeric_text", "structure_page"])
    inv.add_argument("--limit", type=int, default=20)
    export = sub.add_parser("export-ml")
    export.add_argument("output")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "ingest":
            result = ingest(args.pdf, args.manifest, args.db, args.raw_dir, args.layout, args.bbox)
        else:
            with connect(args.db, readonly=args.command != "import") as con:
                if args.command == "import":
                    result = {"imported_records": import_records(con, args.jsonl), **stats(con)}
                elif args.command == "stats":
                    result = stats(con)
                elif args.command == "rates":
                    result = reaction_results(con, args.reactant, args.other, args.temperature, args.reaction_type)
                elif args.command == "search":
                    result = [dict(row) for row in con.execute("""
                        SELECT source_id,pdf_page,snippet(pages_fts,2,'[',']',' … ',40) AS excerpt
                        FROM pages_fts WHERE pages_fts MATCH ? ORDER BY rank LIMIT ?
                        """, (args.query, args.limit))]
                elif args.command == "page":
                    row = con.execute("SELECT text_zlib FROM pages WHERE source_id=? AND pdf_page=?", (args.source, args.number)).fetchone()
                    if not row:
                        raise ValueError("Page not found")
                    print(zlib.decompress(row[0]).decode())
                    return 0
                elif args.command == "inventory":
                    result = [dict(row) for row in con.execute("""
                        SELECT id,pdf_page,kind,label,caption,categories_json,review_status
                        FROM inventory WHERE (? IS NULL OR kind=?) ORDER BY pdf_page,line_start LIMIT ?
                        """, (args.kind, args.kind, args.limit))]
                elif args.command == "export-ml":
                    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
                    result = {"exported_measured_points": export_ml(con, args.output), "path": args.output}
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"jeff: {exc}", file=sys.stderr)
        return 1
