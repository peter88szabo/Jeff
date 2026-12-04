# Jeff — chemical reaction and property atlas

A **native Rust desktop GUI**, a **Python ingestion/analysis package**, and a
shared **SQLite database** for traceable chemical data. Python will also support
the later machine-learning and structure–activity relationship work.

The first source is Calvert, Mellouki, Orlando, Pilling, and Wallington,
*Mechanisms of Atmospheric Oxidation of the Oxygenates* (Oxford University Press,
2011), DOI [10.1093/oso/9780199767076.001.0001](https://doi.org/10.1093/oso/9780199767076.001.0001).

## Run the desktop application

From the repository root, using the local database already built here:

```bash
cargo run --locked --bin jeff
```

Or select another database:

```bash
cargo run --locked --bin jeff -- --db /absolute/path/to/jeff.sqlite
```

The application has two views:

- **Reactions:** enter one reactant to get a reaction list, then select a reaction
  to open its data. Enter two reactants together, such as `methanol + OH`, to
  narrow the results. Order does not matter. One unambiguous pair opens directly.
  Filter by bimolecular, unimolecular, termolecular, photochemical, or equilibrium
  reactions. Each reaction includes all imported associated quantities and products.
- **Properties & other quantities:** find Henry constants, equilibrium data,
  spectra, quantum yields, isotope effects, and other imported quantities.

Try `methanol`, `CH3OH`, `OH`, `Cl`, or `NO3`. For photochemistry, enter
`formaldehyde + hν`, or search `formaldehyde` with the Photochemistry filter and
select the reaction. Filter its records by absorption, quantum yield, or quenching.
`NO2 + NO3` finds equilibrium data; `acetone` has Henry data. Shared formulae may
match multiple species; named species are preferable. Search accepts one or two
molecular reactants and optional photon excitation. Product-side equations and
charged-species syntax are not currently parsed.

Expand a record to see the original publication's citation, with a DOI link when
its identity has been checked. Compilation sources remain internal provenance.
Derived recommendations are labeled separately from original measurements;
unresolved publication attribution is explicit. There is no book-browsing view
or PDF page link in the application.

The `isoprene + OH` query syntax is supported, but isoprene kinetics have not yet
been imported. Unimolecular and termolecular filters are ready for future records;
the current kinetic subset contains bimolecular reactions only.

The GUI uses egui/eframe and rusqlite. A Rust toolchain compatible with the locked
dependencies and a working desktop graphics environment are needed. It has been
developed on Linux; Windows/macOS packaging is not provided yet.

## Current extraction coverage

| Material | Local coverage |
|---|---:|
| Original PDF pages archived and text indexed | 1,634 |
| Distinct numbered tables detected | 743 |
| Table-caption entries, including continuations | 815 |
| Figure-caption entries | 465 |
| Numerical text windows awaiting review | 44,012 |
| Structure-appendix pages indexed | 63 |
| Bibliography entries extracted, excluding the source book itself | 1,863 |
| Structured observations | 509 |
| Species / reactions / product channels | 54 / 8 / 6 |

The **entire source is preserved**, including drawings, plots, and its bibliography.
**The entire book has not yet been converted into validated numerical records.**
Inventory entries are extraction candidates, not measurements.

The initial numerical batch contains 137 rate records, 34 Henry constants,
150 absorption cross sections, 171 quantum yields, 4 Stern–Volmer coefficients,
3 equilibrium records, 4 isotope effects, 2 product yields, 1 branching bound,
and 3 atmospheric loss fractions. There are 508 transcription-checked observations
and one disputed fit explicitly marked for review. Checked means compared with the
book, not independently validated against the original publications.

Kinetic coverage starts with methanol + OH/NO3/Cl and selected dimethyl-ether
oxidation radical reactions, including measured pressures. Recommendations and
fits are distinct from independent measurements. Original publications and secondary
compilation provenance are stored separately. Of the 509 observations, 206 still
need original-publication attribution (Henry compilations, recommended quantum
yields, and one recommended rate); the application labels these as unresolved.

## Rebuild the local source archive

Python 3.11+ with SQLite FTS5 and Poppler (`pdftotext`, `pdftoppm`) are required.
The Python package uses only the standard library.

```bash
PYTHONPATH=src python -m jeff ingest "/absolute/path/to/the/supplied/book.pdf"
PYTHONPATH=src python -m jeff import data/curated/calvert2011.jsonl
```

Ingestion copies the PDF into `data/raw/calvert2011/`, records its SHA-256,
extracts and compresses layout text and positioned words, and builds
`data/processed/jeff.sqlite`. Re-ingesting the same source is a no-op; a different
PDF under the same source ID is rejected. Importing the same curated JSONL is
idempotent and transactional.

To reproduce the initial source-specific curation after ingestion:

```bash
PYTHONPATH=src python scripts/build_curated.py
PYTHONPATH=src python -m jeff import data/curated/calvert2011.jsonl
```

The curation script contains the reviewed transcriptions and strict parsers for
two regular spectral tables. It is **not a generic parser for every table**.

The supplied PDF, extracted text, geometry, previews, database, and exports stay
in ignored local data directories. Source code, source metadata, and curated
factual records are versioned. No source material has been published or uploaded.

## Maintenance CLI and ML preparation

```bash
PYTHONPATH=src python -m jeff stats
PYTHONPATH=src python -m jeff rates "methanol + OH" --temperature 298
PYTHONPATH=src python -m jeff rates "formaldehyde + hv" --reaction-type photochemical
PYTHONPATH=src python -m jeff search '"Henry"'
PYTHONPATH=src python -m jeff inventory --kind figure --limit 20
PYTHONPATH=src python -m jeff page 137
PYTHONPATH=src python -m jeff export-ml data/exports/rate-points.jsonl
```

Reaction lookup returns all **imported** associated records, their original references, and
curated product channels. A temperature query evaluates supported expressions;
it never turns those evaluations into measured points. Pressure interpolation
and prediction for unseen structures are not implemented.

The export carries original-study, reaction, source, and provisional structure
groups to support leakage-aware model development. Structural identifiers need
validation before descriptor generation. No neural network or kernel model has
been trained.

## Verification

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
cargo test --locked
cargo run --locked --bin jeff -- --check
```

The Python tests do not require the original PDF. They check import transactions,
citation links, either-reactant lookup, limits and missing values, unit scaling,
Arrhenius signs and ranges, spectral axis completeness, and ML exclusions.

The GUI can capture its own window for a visual check:

```bash
cargo run --locked --bin jeff -- --screenshot /tmp/jeff.png
cargo run --locked --bin jeff -- --reactant "methanol + OH" --screenshot /tmp/jeff-reaction.png
cargo run --locked --bin jeff -- --reactant "formaldehyde + hv" --screenshot /tmp/jeff-photo.png
```

See [the data model and extraction rules](docs/data-model.md) for units,
provenance, scientific caveats, and the next curation stages.
