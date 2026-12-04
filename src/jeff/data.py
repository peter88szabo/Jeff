"""Validated curated records, lookup, rate-law evaluation, and ML exports."""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path

from .archive import dumps, normalize

KINETIC_UNIT = "cm^3 molecule^-1 s^-1"
CHECKED = "transcription_checked"
REACTION_TYPES = ("all", "bimolecular", "unimolecular", "termolecular", "photochemical", "equilibrium")


def parse_reactants(query, other=None):
    if other:
        query = f"{query} + {other}"
    if any(arrow in query for arrow in ("→", "⇌", "->", "=")):
        raise ValueError("Enter the reactants, for example methanol + OH; products are returned with the reaction")
    molecules, photon = [], False
    for term in query.split("+") if query.strip() else []:
        term = term.strip()
        if not term:
            raise ValueError("Supply a species on each side of +")
        if normalize(term) in ("hv", "hν", "photon", "light"):
            if photon:
                raise ValueError("Specify photon excitation only once")
            photon = True
        else:
            molecules.append(term)
    if len(molecules) > 2 or (photon and not molecules):
        raise ValueError("Search with one or two molecular reactants; add hν for photochemistry")
    return (molecules + ["", ""])[:2], photon


def finite(value, name, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if positive and value <= 0:
        raise ValueError(f"{name} must be positive")


def validate_observation(row):
    for key in ["id", "kind", "source_id", "pdf_page", "unit", "qualifier",
                "origin", "review_status", "study_id", "references", "provenance"]:
        if key not in row:
            raise ValueError(f"Missing observation field: {key}")
    if not row.get("species_id") and not row.get("reaction_id") and not row.get("subject"):
        raise ValueError("An observation needs a species, reaction, or named system/subject")
    if not row["references"] and not (
            row.get("citation_status") == "unresolved"
            and row["provenance"].get("secondary_references")):
        raise ValueError("Supply publication references or explicit unresolved attribution with secondary provenance")
    if row["review_status"] not in (CHECKED, "needs_review"):
        raise ValueError("Unrecognized observation review status")
    if row.get("value") is None and not row.get("expression") and not row.get("structured_value"):
        raise ValueError("Supply a number, expression, or structured value")
    for key in ["value", "temperature_K", "temperature_min_K", "temperature_max_K", "pressure_Pa"]:
        if row.get(key) is not None:
            finite(row[key], key, positive=key.startswith("temperature"))
    if row.get("pressure_Pa", 0) is not None and row.get("pressure_Pa", 0) < 0:
        raise ValueError("Pressure cannot be negative")
    low, high = row.get("temperature_min_K"), row.get("temperature_max_K")
    if low is not None and high is not None and low > high:
        raise ValueError("Reversed temperature interval")
    for key in ("absolute", "relative"):
        value = row.get("uncertainty", {}).get(key)
        if value is not None:
            finite(value, f"uncertainty.{key}")
            if value < 0:
                raise ValueError("Uncertainty cannot be negative")
    if row["kind"] in ("rate_coefficient", "henry_constant", "equilibrium_constant"):
        if row.get("value") is not None and row["value"] < 0:
            raise ValueError("This constant cannot be negative")
    expr = row.get("expression")
    if expr:
        if expr["form"] not in ("modified_arrhenius", "sum_arrhenius"):
            # Other expressions can be archived as structured_value, not executed.
            raise ValueError("Unsupported executable expression")
        for term in expr.get("terms", [expr]):
            for key in ("A", "B_K", "n", "T_ref_K"):
                finite(term[key], key, positive=key in ("A", "T_ref_K"))
    # Also rejects NaN in nested conditions and arbitrary structured values.
    dumps(row)


def import_records(con, path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    ids = set()
    for row in rows:
        key = (row["type"], row["id"])
        if key in ids:
            raise ValueError(f"Duplicate input record {key}")
        ids.add(key)
        if row["type"] == "observation":
            validate_observation(row)
    with con:
        for row in rows:
            typ = row["type"]
            if typ == "species":
                con.execute("""INSERT INTO species VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name,formula=excluded.formula,
                    smiles=excluded.smiles,inchikey=excluded.inchikey,
                    structure_status=excluded.structure_status,details_json=excluded.details_json""",
                    (row["id"], row["name"], row.get("formula"), row.get("smiles"),
                     row.get("inchikey"), row.get("structure_status", "unverified"), dumps(row)))
                con.execute("DELETE FROM aliases WHERE species_id=?", (row["id"],))
                for alias in {row["name"], *row.get("aliases", []), row.get("formula") or row["name"]}:
                    con.execute("INSERT OR IGNORE INTO aliases VALUES (?,?,?)", (row["id"], alias, normalize(alias)))
            elif typ == "reaction":
                con.execute("""INSERT INTO reactions VALUES (?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET label=excluded.label,phase=excluded.phase,
                    reversible=excluded.reversible,rate_scope=excluded.rate_scope,details_json=excluded.details_json""",
                    (row["id"], row["label"], row.get("phase", "gas"), bool(row.get("reversible")),
                     row.get("rate_scope", "total"), dumps(row)))
                con.execute("DELETE FROM participants WHERE reaction_id=?", (row["id"],))
                for role in ("reactant", "product", "collider"):
                    for part in row.get(role + "s", []):
                        finite(part.get("coefficient", 1), "coefficient", positive=True)
                        con.execute("INSERT INTO participants VALUES (?,?,?,?)", (
                            row["id"], part["species_id"], role, part.get("coefficient", 1)))
            elif typ == "channel":
                con.execute("""INSERT INTO channels VALUES (?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET reaction_id=excluded.reaction_id,label=excluded.label,data_json=excluded.data_json""",
                    (row["id"], row["reaction_id"], row["label"], dumps(row)))
                for product in row["products"]:
                    if not con.execute("SELECT 1 FROM species WHERE id=?", (product["species_id"],)).fetchone():
                        raise ValueError(f"Unknown product species: {product}")
                for ref in row["references"]:
                    if not con.execute("SELECT 1 FROM bibliography WHERE id=?", (ref["id"],)).fetchone():
                        raise ValueError(f"Unknown channel reference: {ref}")
            elif typ == "observation":
                columns = ["id", "kind", "species_id", "reaction_id", "source_id", "pdf_page",
                           "table_label", "value", "unit", "temperature_K", "temperature_min_K",
                           "temperature_max_K", "pressure_Pa", "qualifier", "origin",
                           "review_status", "study_id", "data_json"]
                values = [row.get(k) if k != "data_json" else dumps(row) for k in columns]
                updates = ",".join(f"{k}=excluded.{k}" for k in columns[1:])
                con.execute(f"INSERT INTO observations ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)}) "
                            f"ON CONFLICT(id) DO UPDATE SET {updates}", values)
                con.execute("DELETE FROM observation_references WHERE observation_id=?", (row["id"],))
                for ref in row["references"]:
                    con.execute("INSERT INTO observation_references VALUES (?,?,?,?)",
                                (row["id"], ref["id"], ref["label"], ref.get("role", "reported_study")))
            elif typ == "issue":
                con.execute("""INSERT INTO issues VALUES (?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET description=excluded.description,data_json=excluded.data_json""",
                    (row["id"], row["source_id"], row["pdf_page"], row["severity"], row["description"], dumps(row)))
            else:
                raise ValueError(f"Unknown record type {typ}")
    return len(rows)


def evaluate(row, temperature_K):
    """k=A*(T/T_ref)^n*exp(-B/T); B is E_a/R, in kelvin.

    Only checked, uncensored expressions with a stated T interval are executable.
    Evaluation creates no new experimental observation.
    """
    finite(temperature_K, "temperature", positive=True)
    if row["review_status"] != CHECKED or row["qualifier"] != "eq":
        raise ValueError("This record is not an executable checked expression")
    expr = row.get("expression")
    if not expr:
        raise ValueError("This is a reported value, not a temperature expression")
    low, high = row.get("temperature_min_K"), row.get("temperature_max_K")
    if low is None or high is None:
        raise ValueError("No documented temperature validity range")
    if not low <= temperature_K <= high:
        raise ValueError(f"Outside the documented {low:g}–{high:g} K range")
    terms = expr.get("terms", [expr])
    try:
        value = sum(t["A"] * (temperature_K / t["T_ref_K"]) ** t["n"]
                    * math.exp(-t["B_K"] / temperature_K) for t in terms)
    except OverflowError as exc:
        raise ValueError("Expression overflows at this temperature") from exc
    if not math.isfinite(value):
        raise ValueError("Expression is not finite at this temperature")
    return value


def resolve_species(con, query):
    return [dict(row) for row in con.execute("""
        SELECT DISTINCT s.id,s.name,s.formula,s.smiles,s.structure_status
        FROM species s JOIN aliases a ON a.species_id=s.id WHERE a.normalized=? ORDER BY s.name
    """, (normalize(query),))]


def reaction_results(con, reactant, other=None, temperature=None, reaction_type="all"):
    if temperature is not None:
        finite(temperature, "temperature", positive=True)
    (reactant, other), photon = parse_reactants(reactant, other)
    if reaction_type not in REACTION_TYPES:
        raise ValueError("Unknown reaction type")
    if photon:
        if reaction_type not in ("all", "photochemical"):
            raise ValueError("Photon excitation conflicts with the selected reaction type")
        reaction_type = "photochemical"
    first = resolve_species(con, reactant) if reactant else None
    second = resolve_species(con, other) if other else None
    if (reactant and not first) or (other and not second):
        return []
    first_ids = {row["id"] for row in first} if first else set()
    second_ids = {row["id"] for row in second} if second else set()
    results = []
    for rxn in con.execute("SELECT * FROM reactions ORDER BY label"):
        details = json.loads(rxn["details_json"])
        if reaction_type != "all" and details.get("reaction_type") != reaction_type:
            continue
        parts = list(con.execute("SELECT species_id,coefficient FROM participants WHERE reaction_id=? AND role='reactant'", (rxn["id"],)))
        species_ids = {p["species_id"] for p in parts}
        if (reactant and not (species_ids & first_ids)) or (other and not (species_ids & second_ids)):
            continue
        if other:
            allowed = any(a["species_id"] != b["species_id"] or a["coefficient"] >= 2
                          for a in parts if a["species_id"] in first_ids
                          for b in parts if b["species_id"] in second_ids)
            if not allowed:
                continue
        records = []
        for stored in con.execute("SELECT data_json FROM observations WHERE reaction_id=? ORDER BY kind,temperature_K,id", (rxn["id"],)):
            record = json.loads(stored[0])
            record["bibliography"] = [dict(x) for x in con.execute("""
                SELECT b.id,b.raw_text,b.pdf_page_start,b.review_status,r.citation_label
                FROM observation_references r JOIN bibliography b ON b.id=r.bibliography_id
                WHERE r.observation_id=?""", (record["id"],))]
            if temperature is not None and record.get("expression"):
                try:
                    record["calculated_at_K"] = temperature
                    record["calculated_value"] = evaluate(record, temperature)
                except ValueError as exc:
                    record["calculation_unavailable"] = str(exc)
            records.append(record)
        results.append({
            "reaction": json.loads(rxn["details_json"]),
            "channels": [json.loads(x[0]) for x in con.execute("SELECT data_json FROM channels WHERE reaction_id=?", (rxn["id"],))],
            "records": records,
            "coverage": "Only imported records. Missing results do not imply that a reaction is unknown.",
        })
    return results


def export_ml(con, target):
    """Export exact checked measured points only, with leakage-prevention groups."""
    count = 0
    with Path(target).open("w") as out:
        for stored in con.execute("""SELECT data_json FROM observations
                WHERE kind='rate_coefficient' AND review_status=? AND qualifier='eq'
                AND origin IN ('measurement','book_rescaled_measurement')
                AND value>0 AND temperature_K IS NOT NULL ORDER BY id""", (CHECKED,)):
            row = json.loads(stored[0])
            if row.get("exclude_from_ml"):
                continue
            species = [dict(p) for p in con.execute("""SELECT s.id,s.name,s.smiles,s.structure_status
                FROM species s JOIN participants p ON p.species_id=s.id
                WHERE p.reaction_id=? AND p.role='reactant' ORDER BY s.id""", (row["reaction_id"],))]
            row["ml"] = {
                "log10_k": math.log10(row["value"]), "target_unit": row["unit"],
                "study_group": row["study_id"], "reaction_group": row["reaction_id"],
                "reactants": species,
                "structure_group": "|".join(p["id"] for p in species),
                "source_group": row["source_id"],
            }
            out.write(dumps(row) + "\n")
            count += 1
    return count
