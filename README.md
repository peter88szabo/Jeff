# Jeff — chemical reaction and property database

Jeff is a native Rust desktop application for finding gas-phase chemical
reactions, rate coefficients, products, and related properties. It brings
experimental measurements and published expressions into one searchable
interface, with citations to the original research publications.

Rust provides the graphical interface and SQLite queries. Python supports
command-line queries, scientific analysis, and preparation of datasets for future
machine-learning and structure–activity relationship models.

## Run the application

From the repository root:

```bash
cargo run --locked --bin jeff
```

To use a different database:

```bash
cargo run --locked --bin jeff -- --db /absolute/path/to/jeff.sqlite
```

A compatible Rust toolchain and a working desktop graphics environment are
required. The application uses egui/eframe and rusqlite. Development has been on
Linux; Windows and macOS packaging is not provided yet.

## Search reactions

Enter a reactant name or formula, such as `methanol`, `CH3OH`, or `OH`. Jeff lists
matching reactions. Select one to see its measurements, fitted expressions,
products, conditions, and publications.

Enter two reactants together to narrow the results:

```text
methanol + OH
OH + CH3OH
```

Either order works. When a pair identifies one reaction, its details open
automatically. A shared molecular formula can identify several isomers; use a
species name when you need a specific structure.

Reaction filters include bimolecular, unimolecular, termolecular, photochemical,
and equilibrium reactions. For photochemistry, select the Photochemistry filter
or include photon excitation in the query:

```text
formaldehyde + hv
```

Search currently accepts one or two molecular reactants with optional photon
excitation. Product-side equations and charged-species syntax are not yet parsed.

## Inspect rates, products, and publications

Each reaction presents its available data records. Expand a record to inspect:

- The value or temperature-dependent expression and its units.
- Temperature, pressure, experimental method, and reported uncertainty.
- Product-channel information and yields, where available.
- The original publication citation, with a DOI link when verified.

Measurements, literature fits, evaluated recommendations, compiled values, and
model estimates remain distinct. A total reaction rate is separate from the
rates or yields of individual product channels. Missing conditions and unresolved
publication attribution are labeled explicitly.

For supported expressions, enter a temperature to evaluate:

```text
k(T) = A × (T / T_ref)^n × exp(−B / T)
```

Jeff checks the documented validity interval before evaluating an expression.
The reaction plot compares measured rate coefficients and temperature fits.
It does not extrapolate or predict rates for unseen structures.

## Chemical properties and photochemistry

The **Properties & other quantities** view provides species-associated data,
including Henry constants, equilibrium constants, absorption cross sections,
quantum yields, quenching coefficients, isotope effects, and product yields.
Each quantity retains its own definition and units.

Photochemical records retain their wavelength coordinates and product channels.
Absorption cross sections, quantum yields, and quenching coefficients are shown
separately. Calculating a photolysis rate also requires the incident radiation
spectrum.

Database coverage is partial. An empty search means no matching data are
available in the current database; it does not establish that a reaction is
unknown.

## Python command-line interface

Python 3.11+ is required. Run commands from the repository root:

```bash
PYTHONPATH=src python -m jeff stats
PYTHONPATH=src python -m jeff rates "methanol + OH" --temperature 298
PYTHONPATH=src python -m jeff rates "formaldehyde + hv" --reaction-type photochemical
PYTHONPATH=src python -m jeff export-ml data/exports/rate-points.jsonl
```

Queries return matching reaction records, conditions, products, and publication
references. Calculated values remain distinguishable from measured values.

## Machine learning and structure–activity relationships

The Python export prepares measured rate points with study and reaction groupings
for later model development. It excludes limits, fitted values, recommendations,
model estimates, and records needing review. Structural identifiers require
validation before descriptor generation. Neural-network and kernel estimators
are planned; no prediction model has been trained yet.

## Development checks

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo run --locked --bin jeff -- --check --reactant "methanol + OH"
```

Capture the application's own window:

```bash
cargo run --locked --bin jeff -- --reactant "methanol + OH" --screenshot /tmp/jeff.png
```
