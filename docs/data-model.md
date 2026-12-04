# Chemical data model

Jeff stores species, aliases, reactions, product channels, observations, and
publication relationships in SQLite. Observation payloads also use JSON so new
quantities and experimental conditions can be represented without changing every
consumer.

## Species and reactions

Species have stable identifiers, names, aliases, molecular formulas, and optional
structural identifiers. A formula may identify several structures. Structural
identifiers marked `unverified` must be checked before computing molecular
descriptors.

Reaction participants have explicit roles and stoichiometric coefficients.
Reaction types distinguish bimolecular, unimolecular, termolecular,
photochemical, and equilibrium processes. Photon excitation is not a molecular
collision partner.

Total reaction coefficients and product channels are separate. A total rate
cannot be assigned to every branch. Product yields retain their own conditions
and evidence, including whether a coproduct was inferred by atom balance.
Downstream oxidation products must not be presented as elementary-step products.

## Observation records

Each observation contains:

- A stable identifier and an associated species, reaction, or named system.
- A numerical value, supported expression, or structured value.
- Units, qualifier, uncertainty, evidence origin, and review status.
- Temperature and pressure where reported; missing values remain null.
- Additional coordinates and conditions such as wavelength, solvent, bath gas,
  pH, salinity, light conditions, time, altitude, location, and method.
- Publication references and internal audit metadata.

Supported quantities include rates, Henry constants, equilibrium constants,
absorption cross sections, quantum yields, quenching coefficients, isotope
effects, product yields, branching fractions, and environmental loss fractions.
The envelope also supports vapor pressures, phase transition temperatures,
densities, enthalpies, entropies, heat capacities, bond energies, photolysis rates,
lifetimes, concentrations, emissions, and SAR parameters.

Measurements, fitted expressions, evaluated recommendations, rescaled relative
measurements, and model estimates remain distinct. Numerical agreement does not
make them independent experimental evidence. A checked transcription does not
establish independent verification against the original publication.

## Temperature expressions

The executable convention is:

```text
k(T) = A × (T / T_ref_K)^n × exp(−B_K / T)
```

For a simple Arrhenius expression, `B_K = E_a/R`. A positive exponential
`exp(+144/T)` is represented by `B_K = -144`.

For an expression `C T^n exp(−B/T)`, the reference temperature is 1 K and
`A = C × (1 K)^n`. A has the units of the rate coefficient; C has those units
multiplied by K⁻ⁿ. Empirical modified and summed expressions need not have a
simple activation-energy interpretation.

Evaluation requires a checked, uncensored expression and a documented temperature
interval. Extrapolation is refused. Evaluated values are not new experimental
measurements. Pressure dependence must be represented explicitly rather than
inferred from an unspecified pressure.

## Property conventions

Henry constants retain their concentration/partial-pressure convention.
For values in mol L⁻¹ atm⁻¹, multiplying by 1000/101325 gives mol m⁻³ Pa⁻¹.
Physical solubility, effective hydration, and effective dissociation are distinct;
reciprocal definitions must not be combined without conversion.

A concentration equilibrium constant such as
`[N2O5] / ([NO2] × [NO3])` has its stated concentration units. It is not
automatically a dimensionless thermodynamic constant or a rate coefficient.

Spectral and photochemical records retain wavelength coordinates and series
identifiers. Quantum yields are channel-specific and are not forced to sum to
one. A blank cell remains missing; an explicitly reported zero remains zero.
Approximate temperature descriptions do not become invented exact temperatures.
Gas-phase and solution measurements must remain distinguishable.

## Publications and evidence

Public references identify original publications or explicitly labeled evaluation
articles. Full citations are retained; DOI links are supplied only after identity
verification. Verifying a DOI does not verify the numerical values in an article.
Author and year alone may not uniquely identify a publication.

Compiled fits and averages can list `underlying_study` references without
claiming that those studies published the exact derived value. Evaluation
articles use the `evaluation` role. If no original publication has been resolved,
`citation_status` is `unresolved`; no substitute publication is asserted.

Internal audit metadata supports correction and reproducibility. It is separate
from the scientific publication references presented by the application.

## Machine learning and SAR

Measured-point exports include checked, uncensored values with known
temperatures. They exclude upper limits, fits, recommendations, range-only
values, model estimates, and flagged records. Relative-rate recalibration stays
identified.

Do not randomly split temperature points from one study across training and test
sets. Group by original study, reaction, and held-out substrate or chemical
scaffold. The current structure grouping uses species identifiers rather than
computed scaffolds. Validate canonical structures, radicals, stereochemistry,
isotopes, duplicate studies, and applicability domains before modeling.
