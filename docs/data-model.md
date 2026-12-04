# Data model and extraction rules

The archive covers every data type in the book. **Source preservation,
candidate extraction, and scientific curation are distinct stages.**

## Storage layers

| Layer | Contents | Status |
|---|---|---|
| Original PDF | All pages, figures, chemical drawings, tables, and prose | Preserved with SHA-256 |
| Compressed layout text | Native text and page boundaries | Extracted, no OCR required for the text layer |
| Compressed bbox XHTML | Words and their PDF coordinates | Retained for column and superscript recovery |
| Compressed word JSONL | One page of word coordinates per line | Parseable derivative; unmapped control glyphs retained as JSON escapes |
| SQLite pages and full-text index | Searchable content for all pages | Source archive |
| Table/figure/number/structure inventory | Captions and page excerpts | Unreviewed extraction queue |
| Bibliography | Full references, page spans, author/year hints | Automatically segmented |
| Curated JSONL and SQLite observations | Quantities, conditions, channels, provenance | Individually marked checked or needing review |

Native text cannot preserve all reaction arrows, vector drawings, or data
embedded in plots. Figure-caption detection does not identify every uncaptioned
diagram. The original PDF preserves those objects for later extraction.

The original Poppler XHTML contains XML-illegal control characters for some
unmapped PDF glyphs. Use `words.jsonl.gz` for machine processing; the original
`words.xhtml.gz` is preserved unchanged. Neither representation guesses the
meaning of those glyphs.

Table candidates are page excerpts, not asserted exact table borders.
Continuations share a table label. Numeric-text windows also contain axis ticks,
dates, and reference numbers; their count is not a measurement count.

## Observation envelope

The `kind` field is extensible. Existing kinds cover kinetics, Henry constants,
equilibrium, absorption cross sections, quantum yields, quenching, isotope
effects, product yields, branching, and environmental loss fractions.

The same envelope supports vapor pressures, phase transition temperatures,
densities, enthalpies, entropies, heat capacities, bond energies, photolysis rates,
lifetimes, environmental concentrations, emission rates, global budgets, SAR
parameters, and other quantities without adding SQL tables.

Each observation contains:

- A stable ID and a species, reaction, or named `subject` for a system or class.
- A numerical `value`, supported `expression`, or `structured_value`.
- Explicit units, qualifier, uncertainty description, and evidence origin.
- Temperature and pressure when reported; missing values are `null`.
- Additional `coordinates` and `conditions`, such as wavelength, bath gas, pH,
  solvent, salinity, light conditions, time, altitude, location, and method.
- Source ID, PDF page, printed page, table label, and resolved bibliographic IDs.
- Review status: `transcription_checked` or `needs_review`.

“Checked” means compared with the book by the assistant. It does **not** mean
independently verified against the original paper or reviewed by a human chemist.
Uncertainty coverage remains unspecified when the book does not state it.

Fitted values, recommendations, experimental points, rescaled relative
measurements, and model estimates remain separate records. Their numerical
agreement does not make them independent experimental evidence.

## Rates and products

The executable convention is:

```
k(T) = A * (T / T_ref_K)^n * exp(-B_K / T)
```

For simple Arrhenius fits, `B_K = E_a/R`. A printed `exp(+144/T)` becomes
`B_K = -144`. For a printed `C T^n exp(-B/T)`, the stored reference temperature
is 1 K and `A = C × (1 K)^n`. A has the units of k; the printed C has those
units multiplied by K⁻ⁿ. No physical activation-energy interpretation is imposed
on empirical modified or summed fits.

Evaluation requires a checked, uncensored expression and a stated temperature
interval. The GUI refuses extrapolation. It does not derive pressure dependence,
fit new curves, or predict rates for unseen structures.

Current imported kinetic records are bimolecular, in cm³ molecule⁻¹ s⁻¹.
The envelope can store unimolecular and termolecular quantities with their own
units, but plotting mixed rate dimensions together is not supported.

Species and their aliases are separate from molecular formulae. Shared formulae
can identify several isomers or radical structures. SMILES and other structural
identifiers currently carry an `unverified` status.

Total reaction coefficients are separate from product channels. A total rate
cannot be assigned to every branch. Channel records retain their own source and
conditions. The NO3/methanol HNO3 coproduct is explicitly marked as an inferred
hydrogen-abstraction coproduct; the book directly describes CH2OH formation.
Downstream oxidation products must not be presented as elementary-step products.

## Henry, equilibrium, and photochemical conventions

Henry constants retain the book's concentration/partial-pressure definition and
mol L⁻¹ atm⁻¹ units. Separate SI values use ×1000/101325 to obtain mol m⁻³ Pa⁻¹.
Physical solubility, effective hydration, and effective dissociation are
distinguished. Table I-B-1 supplies no acid pH values.

Henry conventions can be reciprocal; see the
[IUPAC recommendations](https://iupac.org/recommendation/henrys-law-constants/).

The NO2 + NO3 ⇌ N2O5 example is an association-direction concentration equilibrium
constant, [N2O5]/([NO2][NO3]), in cm³ molecule⁻¹. It is not dimensionless K, Kp,
or a reaction rate.

Spectra and quantum yields retain wavelength coordinates and series IDs.
Quantum yields are channel-specific and are not forced to sum to one.
A blank cell remains missing; an explicitly tabulated zero remains zero.
“Near 300 K” remains a description. Conditions stated only for a figure are not
automatically assigned to every neighboring table entry.

## References and known issues

The bibliography retains entries spanning pages. Author/year alone is not unique:
two different Langer 1995 studies occur in the initial batch. The curation script
uses full reference text to resolve ambiguity and fails if a match is unclear.
Original DOI strings and possible source typos remain as extracted.

Book metadata is from [Oxford University Press](https://academic.oup.com/book/40909).
Recommendations are those of this 2011 source, not necessarily current evaluations.

The Cl/methanol Garzón fit disagrees between prose and table. Its measurements
remain searchable, but the disputed fit is not evaluated or exported for training.
The methanol/OH recommendation gives two inconsistent uncertainty descriptions;
both are retained. The issues table records these concerns.

## Application search and publication attribution

The desktop application exposes reactions and quantities. Source browsing and
extraction inventory commands are maintenance tools only. Source locations remain
in the stored provenance for audit and correction, with no GUI links to the PDF.

Reactions have an explicit `reaction_type` in their details JSON. Photochemical
excitation is classified separately from unimolecular kinetics; a photon is not
stored as a molecular collision partner. Formaldehyde photolysis links its
absorption, channel quantum yields, quenching, and two product channels. These
quantities alone do not supply a photolysis rate without a radiation field.

One-reactant searches leave selection empty until the user chooses a reaction.
Two-reactant searches match aliases in either order and may select an unambiguous
result. Supplying two aliases for the same species cannot falsely match two
reactants unless the reaction actually consumes at least two of that species.

Public `references` contain original publications or explicitly labeled evaluation
articles. Full extracted citations remain alongside whitespace-normalized citation
text. Verified DOI identities are recorded in `data/curated/publication-links.json`
with metadata-source URLs. A missing DOI does not prevent displaying a citation.
DOI identity verification does not mean numerical values were checked against the
original paper.

The source book and secondary compilations are stored under
`provenance.secondary_references`. An observation with no resolved original
publication has empty public references, `citation_status: unresolved`, and
mandatory secondary provenance. This prevents a secondary compilation from being
presented as an original experiment. Compiled fits and averages can list
`underlying_study` references, explicitly without claiming that the studies
published that exact derived number. Evaluation articles use the `evaluation`
role. Source citations remain available for the extraction audit.

The current unresolved observations are 34 Henry constants, 171 recommended
quantum yields, and one recommended Cl/methanol rate. Product channels that have
not been attributed to an original study are also marked unresolved. Resolving
these requires tracing the compilation back to the individual publications;
a nearby citation is not sufficient to assign a numerical point to a study.

## Machine learning and SAR

The initial ML export includes exact checked measured points with positive rates
and known temperatures. It excludes upper limits, fits, recommendations,
range-only values, model estimates, and flagged records. Relative-rate
recalibration remains identified. This is preparation for future training.

Do not randomly split temperature points from one study across train and test.
Group by original study, reaction, and held-out substrate or chemical scaffold.
The exported `structure_group` is currently an ID-based grouping placeholder,
not a computed scaffold. Same-substrate leakage across oxidants still needs to
be addressed. Validate canonical structures, radicals, stereochemistry, isotopes,
duplicate studies across sources, and applicability domains before modeling.
