"""Reproduce the first source-checked batch; not an automatic chemistry parser.

Numbers below were transcribed from rendered book pages, with the original
table scaling retained. Review concerns are retained as issues/record notes.
Run after ingestion: PYTHONPATH=src python scripts/build_curated.py
"""
import json
import re
from pathlib import Path
from jeff.archive import connect, dumps, read_pages

DB = Path("data/processed/jeff.sqlite")
OUT = Path("data/curated/calvert2011.jsonl")
con = connect(DB, readonly=True)
rows = []
unit = "cm^3 molecule^-1 s^-1"
source = "calvert2011"


def ref(author, year, contains=None, label=None):
    found = list(con.execute("SELECT * FROM bibliography WHERE first_author=? AND year_label=?", (author, year)))
    if contains:
        found = [r for r in found if contains in r["raw_text"]]
    if len(found) != 1:
        raise ValueError(f"Ambiguous/missing reference {author} {year}: {[dict(r) for r in found]}")
    r = found[0]
    return {"id": r["id"], "label": label or f"{author} ({year})", "role": "reported_study",
            "full_citation_as_extracted": r["raw_text"], "bibliography_pdf_page": r["pdf_page_start"]}


book = {"id": "calvert2011:book", "label": "Calvert et al. (2011)", "role": "compilation"}


def species(id, name, formula=None, aliases=(), smiles=None):
    rows.append({"type": "species", "id": id, "name": name, "formula": formula,
                 "aliases": list(aliases), "smiles": smiles, "structure_status": "unverified",
                 "notes": "Names resolved for lookup; structural identifiers require a separate chemistry review before descriptor generation."})


def reaction(id, label, reactants, products=(), **kw):
    rows.append({"type": "reaction", "id": id, "label": label,
                 "reactants": [{"species_id": x, "coefficient": 1} for x in reactants],
                 "products": [{"species_id": x, "coefficient": 1} for x in products],
                 "phase": "gas", "reversible": False, "rate_scope": "total",
                 "notes": "Total rate coefficients are not individual product-channel rates.", **kw})


def observation(id, kind, page, refs, **kw):
    row = {
        "type": "observation", "id": id, "kind": kind, "source_id": source,
        "pdf_page": page, "table_label": None, "unit": unit, "value": None,
        "temperature_K": None, "temperature_min_K": None, "temperature_max_K": None,
        "pressure_Pa": None, "qualifier": "eq", "origin": "measurement",
        "review_status": "transcription_checked", "study_id": refs[0]["id"],
        "references": refs, "conditions": {"pressure_status": "not_reported_in_selected_source"},
        "provenance": {"printed_page": page-15, "review_method": "assistant_transcription_against_rendered_pdf",
                       "original_paper_checked": False}, **kw,
    }
    rows.append(row)
    return row


def points(prefix, rxn, page, table, reference, scale, data, method, **kw):
    for i, point in enumerate(data):
        T, value, uncertainty = point[:3]
        extra = {}
        if len(point) > 3:
            extra["temperature_uncertainty_K"] = point[3]
        observation(f"{prefix}:{i+1:02d}", "rate_coefficient", page, [reference], reaction_id=rxn,
                    table_label=table, value=value*scale, temperature_K=T,
                    uncertainty={"absolute": uncertainty*scale if uncertainty is not None else None,
                                 "kind": "reported_plus_minus", "coverage": "not_specified_in_table"},
                    method=method, reported={"scaled_k": value, "scaled_uncertainty": uncertainty,
                                             "multiplier_to_k": scale, **extra}, **kw)


def fit(id, rxn, page, table, reference, A, B, n, low, high, **kw):
    return observation(id, "rate_coefficient", page, [reference], reaction_id=rxn, table_label=table,
                       temperature_min_K=low, temperature_max_K=high, origin="literature_fit",
                       expression={"form": "modified_arrhenius", "A": A, "B_K": B, "n": n,
                                   "T_ref_K": 1, "formula": "A * (T / T_ref_K)^n * exp(-B_K / T)",
                                   "A_unit": unit}, **kw)


species("methanol", "methanol", "CH4O", ["CH3OH", "methyl alcohol"], "CO")
species("OH", "hydroxyl radical", "HO", ["OH", "HO radical"], "[OH]")
species("Cl", "chlorine atom", "Cl", ["chlorine radical"], "[Cl]")
species("NO3", "nitrate radical", "NO3", ["NO3 radical"])
species("NO2", "nitrogen dioxide", "NO2")
species("N2O5", "dinitrogen pentoxide", "N2O5")
species("water", "water", "H2O", [], "O")
species("hydroxymethyl", "hydroxymethyl radical", "CH3O", ["CH2OH"], "[CH2]O")
species("methoxy", "methoxy radical", "CH3O", ["CH3O radical"], "C[O]")
species("HCl", "hydrogen chloride", "HCl")
species("HNO3", "nitric acid", "HNO3")
species("O2", "molecular oxygen", "O2", ["oxygen"])
species("HO2", "hydroperoxyl radical", "HO2")
species("methoxymethyl", "methoxymethyl radical", "C2H5O", ["CH3OCH2"], "CO[CH2]")
species("methoxymethylperoxy", "methoxymethylperoxy radical", "C2H5O3", ["CH3OCH2O2"])
species("NO", "nitric oxide", "NO")
species("methylperoxy", "methylperoxy radical", "CH3O2", ["CH3O2"])

henry = [
    ("methanol", "methanol", "CH4O", 200, [], "physical"),
    ("ethanol", "ethanol", "C2H6O", 180, ["C2H5OH", "ethyl alcohol"], "physical"),
    ("1-propanol", "1-propanol", "C3H8O", 140, ["n-propanol"], "physical"),
    ("2-propanol", "2-propanol", "C3H8O", 130, ["i-propanol", "isopropanol"], "physical"),
    ("1-butanol", "1-butanol", "C4H10O", 110, ["n-butanol"], "physical"),
    ("1-pentanol", "1-pentanol", "C5H12O", 79, ["n-pentanol"], "physical"),
    ("ethylene-glycol", "ethylene glycol", "C2H6O2", 4e6, ["ethane-1,2-diol"], "physical"),
    ("1,3-propanediol", "1,3-propanediol", "C3H8O2", 9.2e5, ["1,3-propane diol"], "physical"),
    ("methyl-hydroperoxide", "methyl hydroperoxide", "CH4O2", 310, ["CH3OOH"], "physical"),
    ("ethyl-hydroperoxide", "ethyl hydroperoxide", "C2H6O2", 340, ["C2H5OOH"], "physical"),
    ("dimethyl-ether", "dimethyl ether", "C2H6O", 1, ["CH3OCH3"], "physical"),
    ("diethyl-ether", "diethyl ether", "C4H10O", 1, [], "physical"),
    ("MTBE", "methyl tert-butyl ether", "C5H12O", 1.7, ["MTBE", "methyl t-butyl ether"], "physical"),
    ("formaldehyde", "formaldehyde", "CH2O", 5700, ["HCHO", "methanal"], "effective_hydration"),
    ("acetaldehyde", "acetaldehyde", "C2H4O", 13, ["CH3CHO", "ethanal"], "effective_hydration"),
    ("propanal", "propanal", "C3H6O", 9.4, ["propionaldehyde"], "effective_hydration"),
    ("butanal", "butanal", "C4H8O", 7.9, ["butyraldehyde", "Butryaldehyde"], "effective_hydration"),
    ("benzaldehyde", "benzaldehyde", "C7H6O", 38, [], "effective_hydration"),
    ("glyoxal", "glyoxal", "C2H2O2", 3.6e5, ["ethanedial"], "effective_hydration"),
    ("acetone", "acetone", "C3H6O", 27, ["propanone"], "effective_hydration"),
    ("butanone", "butanone", "C4H8O", 14, ["2-butanone"], "effective_hydration"),
    ("2-pentanone", "2-pentanone", "C5H10O", 12, [], "effective_hydration"),
    ("3-pentanone", "3-pentanone", "C5H10O", 20, [], "effective_hydration"),
    ("methyl-formate", "methyl formate", "C2H4O2", 4.3, [], "physical"),
    ("methyl-acetate", "methyl acetate", "C3H6O2", 9.2, [], "physical"),
    ("methyl-propanoate", "methyl propanoate", "C4H8O2", 6, [], "physical"),
    ("methyl-hexadecanoate", "methyl hexadecanoate", "C17H34O2", .3, ["methyl palmitate"], "physical"),
    ("ethyl-acetate", "ethyl acetate", "C4H8O2", 6.7, [], "physical"),
    ("propyl-acetate", "n-propyl acetate", "C5H10O2", 4.7, [], "physical"),
    ("formic-acid", "formic acid", "CH2O2", 5300, ["HCOOH"], "effective_dissociation"),
    ("acetic-acid", "acetic acid", "C2H4O2", 6200, ["CH3COOH"], "effective_dissociation"),
    ("propionic-acid", "propionic acid", "C3H6O2", 4100, [], "effective_dissociation"),
    ("methyl-nitrate", "methyl nitrate", "CH3NO3", 2, [], "physical"),
    ("ethyl-nitrate", "ethyl nitrate", "C2H5NO3", 1.6, [], "physical"),
]
sander = ref("Sander", "1999")
for id, name, formula, value, aliases, convention in henry:
    if id != "methanol":
        species(id, name, formula, aliases, "CCO" if id == "ethanol" else None)
    observation(f"henry:{id}:sander1999", "henry_constant", 32, [sander, book],
                species_id=id, table_label="I-B-1", value=value, unit="mol L^-1 atm^-1",
                temperature_K=298, origin="book_compilation",
                definition="aqueous concentration / gas partial pressure",
                convention=convention, conditions={"solvent": "water", "pH": None, "pressure_status": "not_reported"},
                normalized_si={"value": value*1000/101325, "unit": "mol m^-3 Pa^-1",
                               "conversion": "reported_value * 1000 / 101325"},
                provenance={"printed_page": 17, "context_pdf_pages": [32,33],
                            "review_method": "assistant_transcription_against_rendered_pdf", "original_paper_checked": False},
                notes="Book averages of Sander values, excluding outliers. Page 18 describes effective hydration/dissociation; pH and individual-species hydration fractions are not supplied.")

reaction("OH+methanol", "OH + CH3OH → products", ["OH", "methanol"])
reaction("NO3+methanol", "NO3 + CH3OH → products", ["NO3", "methanol"])
reaction("Cl+methanol", "Cl + CH3OH → products", ["Cl", "methanol"])
reaction("methoxymethyl+O2", "CH3OCH2 + O2 → products", ["methoxymethyl", "O2"],
         notes="Pressure-dependent competition between stabilized adduct and other channels; product channels not yet curated.")
reaction("methoxymethylperoxy+NO", "CH3OCH2O2 + NO → products", ["methoxymethylperoxy", "NO"])
reaction("methoxymethylperoxy+methylperoxy", "CH3OCH2O2 + CH3O2 → products", ["methoxymethylperoxy", "methylperoxy"])
reaction("NO2+NO3=N2O5", "NO2 + NO3 ⇌ N2O5", ["NO2", "NO3"], ["N2O5"],
         reversible=True, rate_scope="equilibrium", notes="Concentration-based association equilibrium constant, not a reaction rate.")

oh = "OH+methanol"
rr_note = "Book-relative-rate value rescaled using the reference rate in table footnotes; quoted uncertainty excludes reference-rate uncertainty (pp. 112–113). Pressure of reference calibration is not assigned to this experiment."
initial = [
    ("Campbell","1976",292,.95,.10,"RR (n-C4H10)",None),
    ("Overend","1978",296,1.06,.10,"FP–RA",2),
    ("Ravishankara","1978",298,1.,.1,"FP–RF",None),
    ("Barnes","1982a",300,1.,None,"RR (C2H4)",None),
    ("Tuazon","1983",300,.9,.07,"RR (CH3OCH3)",3),
    ("Hägele","1983",298,.79,.20,"PLP–RF",None),
    ("Meier","1985a",300,.77,None,"DF–LIF",None),
    ("Klöpffer","1986",300,1.1,None,"RR (toluene)",None),
    ("Pagsberg","1988",298,.88,.18,"PR–UV abs.",None),
    ("McCaulley","1989",298,1.01,.10,"DF–LIF",2),
]
for author,year,T,k,u,method,tu in initial:
    points(f"methanol:OH:{author}:{year}",oh,133,"II-B-1",ref(author,year),1e-12,
           [(T,k,u,tu)],method,origin=("fit_evaluated_in_book" if author in ("Hägele","Meier")
               else "book_rescaled_measurement" if method.startswith("RR") else "measurement"),
           notes=rr_note if method.startswith("RR") else "")

green = ref("Greenhill","1986")
wall = ref("Wallington","1987b")
hess = ref("Hess","1989")
jim = ref("Jiménez","2003")
dillon = ref("Dillon","2005")
atkinson = ref("Atkinson","2006")
points("methanol:OH:Greenhill1986",oh,133,"II-B-1",green,1e-12,
       [(260,.54,.04),(292,.76,.04),(300,.75,.08),(331,1.13,.05),(362,1.44,.06),
        (453,1.44,.09),(465,1.35,.08),(570,2.06,.17),(597.5,2.67,.24),(669,2.79,.25),(803,5.76,.59)],"FP–RA")
points("methanol:OH:Wallington1987b",oh,133,"II-B-1",wall,1e-12,
       [(240,.657,.046),(296,.861,.047),(350,1.25,.08),(400,1.41,.12),(440,1.62,.14)],"FP–RF")
points("methanol:OH:Hess1989",oh,133,"II-B-1",hess,1e-12,
       [(294,.934,.041),(332,1.09,.05),(380,1.33,.06),(441,1.69,.07),(505,2.10,.09),
        (528,2.31,.10),(626,3.01,.13),(709,3.96,.20),(787,5.05,.24),(866,6.18,.32)],"PLP–LIF")
for author,year,T,k,u,method,tu in [
    ("Nelson","1990a",298,.90,.09,"PR–UV abs.",2),
    ("Nelson","1990a",298,.95,.21,"RR (c-C6H12)",2),
    ("Picquet","1998",298,.90,.08,"RR (n-C5H12)",4),
    ("Oh","2001",298,.83,.07,"RR (cyclo-C6H12)",2),
    ("Oh","2001",298,.96,.10,"RR (C2H5OH)",2),
    ("Sørensen","2002",296,.761,.048,"RR (C2H4)",None),
    ("Sørensen","2002",296,.788,.047,"RR (C2H2)",None),
]:
    points(f"methanol:OH:{author}:{year}:{k}",oh,134,"II-B-1",ref(author,year),1e-12,
           [(T,k,u,tu)],method,origin="book_rescaled_measurement" if method.startswith("RR") else "measurement",
           notes=rr_note if method.startswith("RR") else "")
points("methanol:OH:Jimenez2003",oh,134,"II-B-1",jim,1e-12,
       [(235,.63,.15),(244,.673,.005),(251,.729,.033),(259,.698,.059),(260,.670,.049,1),
        (273,.759,.025),(285,.866,.036),(298,.93,.11),(315,.953,.014),(330,1.03,.027),
        (345,1.13,.054),(360,1.29,.12)],"PLP–LIF")
points("methanol:OH:Dillon2005",oh,134,"II-B-1",dillon,1e-12,
       [(210,.599,.020),(214,.523,.015),(218,.634,.012),(219,.642,.037),(223,.620,.009),
        (226,.630,.009),(228,.653,.027),(231,.663,.006),(232,.632,.010),(240,.706,.012),
        (241,.675,.019),(253,.766,.021),(263,.780,.011),(273,.808,.008),(298,.93,.07),
        (322,1.10,.01),(328,1.12,.02),(351,1.22,.02)],"PLP–LIF")

for author,year,A,Au,B,Bu,lo,hi in [
    ("Hägele","1983",12,3,810,50,295,420),("Meier","1985a",11,3,798,45,300,1010),
    ("Greenhill","1986",8,1.9,664,88,260,803),("Wallington","1987b",4.8,1.2,480,70,240,440),
    ("Jiménez","2003",3.6,.8,415,70,235,360),
]:
    fit(f"fit:methanol:OH:{author}{year}",oh,134 if year=="2003" else 133,"II-B-1",ref(author,year),
        A*1e-12,B,0,lo,hi,parameter_uncertainties={"A":Au*1e-12,"B_K":Bu,"coverage":"not_specified"})
fit("fit:methanol:OH:Hess1989",oh,134,"II-B-1",hess,5.89e-20,-833,2.65,294,866,
    reported_expression="5.89e-20 T^2.65 exp(833/T)",notes="Table footnote f.")
fit("fit:methanol:OH:Dillon2005",oh,134,"II-B-1",dillon,6.67e-18,-140,2,210,351,
    reported_expression="6.67e-18 T^2 exp(140/T)",notes="Table footnote k.")
r=fit("recommended:methanol:OH:wide",oh,132,None,book,6.38e-18,-144,2,210,866,
      reported_expression="6.38e-18 T^2 exp(144/T)")
r["origin"]="book_recommendation";r["references"] += [wall,hess,jim,dillon]
r=fit("recommended:methanol:OH:atmospheric",oh,132,None,atkinson,2.85e-12,345,0,210,300,
      reported_expression="2.85e-12 exp(-345/T)")
r["origin"]="book_recommendation"
observation("recommended:methanol:OH:298","rate_coefficient",132,[atkinson],reaction_id=oh,value=9e-13,
            temperature_K=298,origin="book_recommendation",
            uncertainty={"absolute":1e-13,"relative":.15,"kind":"book_recommendation"},
            notes="Source gives both ±1.0e-13 and ±15%; these are retained separately, not reconciled.")

no3="NO3+methanol"
canosa=ref("Canosa-Mas","1989")
langer=ref("Langer","1995",contains="aliphatic alcohols",label="Langer and Ljungström (1995)")
points("methanol:NO3:Wallington1987",no3,136,"II-B-2",ref("Wallington","1987"),1e-16,
       [(298,6,None,2)],"FP–A",qualifier="le")
points("methanol:NO3:Canosa1989",no3,136,"II-B-2",canosa,1e-16,
       [(294,2.1,1.1),(323,4.61,.92),(348,6.8,2.7),(373,12.9,4.9),(423,31.1,8.4),
        (428,25.1,4.5),(473,63.2,13.5)],"DF–A")
points("methanol:NO3:Langer1995",no3,136,"II-B-2",langer,1e-16,
       [(258,.21,.10),(273,.87,.55),(295,1.32,.24),(324,2.72,.50),(348,4.24,.70),(367,6.21,.32)],"DF–A")
fit("fit:methanol:NO3:Canosa1989",no3,136,"II-B-2",canosa,1.25e-12,2562,0,294,473,
    parameter_uncertainties={"B_K":241,"coverage":"not_specified"})
fit("fit:methanol:NO3:Langer1995",no3,136,"II-B-2",langer,.936e-12,2652,0,258,367,
    parameter_uncertainties={"B_K":312,"coverage":"not_specified"},
    notes="Table footnote b: parameters from an unweighted least-squares analysis by Atkinson et al. (2006).")
r=fit("recommended:methanol:NO3",no3,137,None,atkinson,9.4e-13,2650,0,250,370,
      notes="Book warns of possible high bias from secondary NO3 loss. Recommendation as of 2011.")
r["origin"]="book_recommendation"
observation("recommended:methanol:NO3:298","rate_coefficient",137,[atkinson],reaction_id=no3,
            value=1.3e-16,temperature_K=298,origin="book_recommendation",
            uncertainty={"relative":.5,"kind":"approximate"},notes="Potential secondary NO3 loss bias discussed in source.")

cl="Cl+methanol"
for author,year,T,k,u,method,tu in [
    ("Wallington","1988g",295,4.73,.42,"RR (C2H6)",2),
    ("Nelson","1990a",298,5.08,.38,"RR (c-C6H12)",2),
    ("Dóbé","1993",298,6.14,.67,"DF–EPR",2),
    ("Tyndall","1999",298,5.1,.4,"PLP–RF",2),
    ("Tyndall","1999",295,5.6,.6,"RR (C2H6)",2),
    ("Tyndall","1999",295,6.0,.3,"RR (C2H4)",2),
    ("Smith","2002b",295,5.6,.2,"PLP–IR",None),
    ("Seakins","2004",298,5.83,.77,"PLP–IR absorption",None),
    ("Seakins","2004",298,5.38,.25,"PLP–IR emission",None),
    ("Seakins","2004",243,5.08,.84,"PLP–IR",None),
    ("Taketani","2005",295,5.35,.24,"FP–LIF",2),
]:
    points(f"methanol:Cl:{author}:{year}:{k}",cl,137,"II-B-3",ref(author,year),1e-11,
           [(T,k,u,tu)],method,origin="book_rescaled_measurement" if method.startswith("RR") else "measurement",
           notes=rr_note if method.startswith("RR") else "")
observation("methanol:Cl:Michael1979a","rate_coefficient",137,[ref("Michael","1979a")],
            reaction_id=cl,table_label="II-B-3",value=6.33e-11,temperature_min_K=200,temperature_max_K=500,
            uncertainty={"absolute":.70e-11,"coverage":"not_specified"},
            notes="One reported coefficient over 200–500 K. No individual temperatures invented; table omits suffix a from citation.")
garzon=ref("Garzón","2006")
points("methanol:Cl:Garzon2006",cl,137,"II-B-3",garzon,1e-11,
       [(266,4.40,.38),(282,4.78,.46),(298,5.44,.34),(312,5.85,.40),(330,6.57,.50),
        (343,6.94,.38),(354,7.29,.54),(380,8.08,.48)],"FP–RF")
fit("fit:methanol:Cl:Garzon2006",cl,137,"II-B-3",garzon,3.55e-10,559,0,266,380,
    review_status="needs_review",parameter_uncertainties={"A":.22e-10,"B_K":40},
    notes="Table B=559±40 K conflicts with prose +533±77 in exp(+B/T). Preserved but not executable pending original-paper verification.")
observation("recommended:methanol:Cl:298","rate_coefficient",137,[book],reaction_id=cl,
            value=5.5e-11,temperature_K=298,origin="book_recommendation",uncertainty={"relative":.10})

for rxn,label,products,page,refs,note in [
    (oh,"Methyl H abstraction",["hydroxymethyl","water"],138,[book],"Total OH rate also includes the competing methoxy channel."),
    (oh,"Hydroxyl H abstraction",["methoxy","water"],138,[book],"Contribution increases with temperature."),
    (no3,"Favored methyl H abstraction",["hydroxymethyl","HNO3"],139,[canosa,langer],"Source identifies CH2OH formation; HNO3 is the atom-balanced hydrogen-abstraction coproduct. Coproduct inferred, not explicitly drawn on this page."),
    (cl,"Dominant methyl H abstraction",["hydroxymethyl","HCl"],139,[book,garzon],"Source reports >95% at room temperature. Minor products not fully specified."),
]:
    rows.append({"type":"channel","id":f"{rxn}:channel:{'+'.join(products)}","reaction_id":rxn,"label":label,
                 "products":[{"species_id":s,"coefficient":1} for s in products],
                 "source_id":source,"pdf_pages":[page,139] if page==138 else [page],
                 "references":refs,"review_status":"transcription_checked",
                 "product_evidence":"inferred_coproduct" if rxn==no3 else "explicit_in_source",
                 "notes":note})

seh=ref("Sehested","1997");mar=ref("Maricq","1997b")
for i,(T,k,u,p) in enumerate([(296,10.9,.3,750),(296,10.7,.4,150),(296,9.5,.4,75),
    (220,12.9,1.7,111),(229,12.4,2.,118),(252,13.1,1.8,108),(270,10.2,1.2,120),
    (295,9.3,1.2,120),(295,10.,1.3,206),(295,10.8,1.3,442),(295,11.6,1.8,480),(295,11.8,1.2,690)]):
    points(f"methoxymethyl:O2:{i+1}","methoxymethyl+O2",312,"III-B-4",seh if i<3 else mar,1e-12,
           [(T,k,u)],"PR–UV abs." if i<3 else "PLP–UV/IR abs.",pressure_Pa=p*101325/760,
           conditions={"pressure_status":"reported","reported_pressure":{"value":p,"unit":"Torr"},
                       "bath_gas":None,"conversion":"1 Torr = 101325/760 Pa"})
points("methoxymethylperoxy:NO","methoxymethylperoxy+NO",312,"III-B-4",
       ref("Langer","1995",contains="Ellermann"),1e-12,[(296,9.1,1.)],"PR–UV abs.")
points("methoxymethylperoxy:CH3O2","methoxymethylperoxy+methylperoxy",312,"III-B-4",
       ref("Shallcross","2005"),1e-12,[(298,1.1,None)],"Estimated",origin="model_estimate")

osthoff=ref("Osthoff","2007")
observation("equilibrium:N2O5:fit","equilibrium_constant",558,[osthoff],
            reaction_id="NO2+NO3=N2O5",unit="cm^3 molecule^-1",origin="literature_fit",
            temperature_min_K=278,temperature_max_K=323,
            definition="[N2O5] / ([NO2] * [NO3]); number concentrations in molecule cm^-3",
            expression={"form":"modified_arrhenius","A":5.1e-27,"B_K":-10871,"n":0,"T_ref_K":1,
                        "A_unit":"cm^3 molecule^-1"},
            notes="Association-direction Kc. Not dimensionless K, not Kp, not a rate coefficient.")
for T,K in [(298,3.55e-11),(295,5.13e-11)]:
    observation(f"equilibrium:N2O5:{T}","equilibrium_constant",558,[osthoff],
                reaction_id="NO2+NO3=N2O5",unit="cm^3 molecule^-1",value=K,temperature_K=T,
                origin="fit_evaluated_in_book",definition="[N2O5] / ([NO2] * [NO3])")

for isotope,value,u in [("CD2O",1.65,.03),("CDHO",1.28,.02),("13CH2O",.96,.02),("CH2(18O)",.97,.02)]:
    observation(f"isotope:formaldehyde:{isotope}","kinetic_isotope_effect",558,
                [ref("D’Anna","2003"),ref("Feilberg","2004")],species_id="formaldehyde",
                unit="1",value=value,temperature_K=298,origin="book_compilation",
                definition=f"k(OH + CH2O) / k(OH + {isotope})",
                uncertainty={"absolute":u,"coverage":"3 standard deviations (book estimate)"})
for pathway,value in [("OH oxidation",.63),("dry deposition",.30),("wet deposition",.07)]:
    observation(f"methanol:loss:{pathway}","atmospheric_loss_fraction",139,
                [ref("von Kuhlmann","2003")],species_id="methanol",value=value,unit="1",
                origin="model_estimate",conditions={"model":"global atmospheric model","pathway":pathway},
                notes="Model budget fractions; not elementary branching fractions.")

for T,fraction in [(298,.11),(393,.22)]:
    observation(f"methanol:OH:methoxy-yield:{T}","product_yield",139,[ref("Hägele","1983")],
                reaction_id=oh,value=fraction,unit="1",temperature_K=T,
                conditions={"product_species_id":"methoxy"},notes="Reported CH3O product yield.")
observation("methanol:Cl:branch-lower-bound","branching_fraction",139,[book,garzon],
            reaction_id=cl,value=.95,unit="1",qualifier="gt",origin="book_compilation",
            conditions={"temperature_description":"room temperature","product_species_id":"hydroxymethyl"},
            notes="Room temperature is not converted into an invented exact temperature.")

# These two regular numerical tables were compared with rendered PDF pages.
# Strict token/axis coverage checks prevent silent column shifts or missing rows.
pages=read_pages("data/raw/calvert2011/layout.txt.gz")
meller=ref("Meller","2000")
spectral={}
for line in pages[999].splitlines():
    tokens=line.split()
    if len(tokens) not in (6,8) or not all(re.fullmatch(r"\d+(?:\.\d+)?",t) for t in tokens):
        continue
    for i in range(0,len(tokens),2):
        wavelength=int(tokens[i]);value=float(tokens[i+1])
        if wavelength in spectral:raise ValueError("Duplicate wavelength in IX-B-1")
        spectral[wavelength]=value
if sorted(spectral)!=list(range(226,376)):raise ValueError("Incomplete absorption table")
for wavelength,value in sorted(spectral.items()):
    observation(f"spectrum:formaldehyde:{wavelength}","absorption_cross_section",1000,[meller],
                species_id="formaldehyde",table_label="IX-B-1",value=value*1e-21,unit="cm^2 molecule^-1",
                temperature_K=298,origin="book_recommendation",
                coordinates={"wavelength":{"value":wavelength,"unit":"nm"}},
                series_id="CH2O:absorption:298K:Meller2000",
                reported={"scaled_cross_section":value,"multiplier_to_cross_section":1e-21},
                provenance={"printed_page":985,"review_method":"strict_table_parser_and_assistant_visual_comparison",
                            "original_paper_checked":False})

calvert2008=ref("Calvert","2008")
quantum={}
for line in pages[1001].splitlines():
    tokens=line.split()
    if len(tokens) not in (6,11,12) or not all(re.fullmatch(r"\d+(?:[.,]\d+)?",t) for t in tokens):
        continue
    if tokens[0]=="240": tokens.insert(2,None)  # The source has a blank phi_II cell.
    for i in range(0,len(tokens),3):
        wavelength=int(tokens[i])
        if wavelength in quantum:raise ValueError("Duplicate wavelength in IX-B-2")
        quantum[wavelength]=[float(t.replace(",",".")) if t is not None else None for t in tokens[i+1:i+3]]
if sorted(quantum)!=[240,250,260,269]+list(range(279,361)):raise ValueError("Incomplete quantum yield table")
for wavelength,values in sorted(quantum.items()):
    for channel,value in zip(("I","II"),values):
        if value is None:continue
        conditions={"primary_process":"CH2O + photon -> H + HCO" if channel=="I" else "CH2O + photon -> CO + H2",
                    "bath_gas":"air" if channel=="II" else None,
                    "temperature_description":"near 300 K" if channel=="II" and wavelength>=340 else "not assigned from figure conditions",
                    "pressure_status":"reported_in_table_footnote" if channel=="II" and wavelength>=340 else "not_assigned"}
        observation(f"quantum:formaldehyde:{channel}:{wavelength}","quantum_yield",1002,[calvert2008],
                    species_id="formaldehyde",table_label="IX-B-2",value=value,unit="1",origin="book_recommendation",
                    pressure_Pa=101325 if channel=="II" and wavelength>=340 else None,
                    coordinates={"wavelength":{"value":wavelength,"unit":"nm"}},conditions=conditions,
                    series_id=f"CH2O:quantum_yield:{channel}:Calvert2008",
                    notes="Table recommendations preserved individually; sums are not forced to one. The blank phi_II at 240 nm is missing, not zero. Decimal comma 0,48 at 250 nm is 0.48 in the rendered source.",
                    provenance={"printed_page":987,"review_method":"strict_table_parser_and_assistant_visual_comparison",
                                "original_paper_checked":False})
for T,wavelength,value,u in [(300,329,.26,.10),(300,353,1.12,.17),(220,329,.39,.07),(220,353,2.47,.59)]:
    observation(f"quenching:formaldehyde:{T}:{wavelength}","stern_volmer_coefficient",1002,[ref("Moortgat","1983")],
                species_id="formaldehyde",value=value*1e-19,unit="cm^3 molecule^-1",temperature_K=T,
                definition="k_q/k_d in 1/phi_II = 1 + (k_q/k_d)[M]",
                coordinates={"wavelength":{"value":wavelength,"unit":"nm"}},
                conditions={"bath_gas":"air","pressure_status":"not_reported"},
                uncertainty={"absolute":u*1e-19,"coverage":"not_specified_in_source_passage"})

rows += [
    {"type":"issue","id":"calvert2011:Cl-methanol-fit-conflict","source_id":source,"pdf_page":137,
     "severity":"blocks_expression_evaluation",
     "description":"Cl + methanol: table II-B-3 gives B=559±40 K; prose prints exp[+(533±77)/T]. Keep both and check Garzón et al. (2006) before evaluating the fit."},
    {"type":"issue","id":"calvert2011:OH-methanol-uncertainty","source_id":source,"pdf_page":132,
     "severity":"source_inconsistency",
     "description":"Recommended 298 K value is (9.0±1.0)e-13 with stated ±15%; both uncertainty descriptions retained."},
    {"type":"issue","id":"calvert2011:henry-effective-conventions","source_id":source,"pdf_page":33,
     "severity":"conditions_incomplete",
     "description":"Table I-B-1 includes effective hydration/dissociation constants. Acid pH and individual hydration fractions are not supplied; do not merge indiscriminately with intrinsic Henry constants."},
]

# Photochemical data belong to an explicit reaction, with separate product channels.
# Photon excitation is not counted as a molecular collision partner.
for id, name, formula, aliases in [
    ("H", "hydrogen atom", "H", ["H radical"]),
    ("HCO", "formyl radical", "CHO", ["HCO"]),
    ("CO", "carbon monoxide", "CO", []),
    ("H2", "molecular hydrogen", "H2", []),
]:
    species(id, name, formula, aliases)
photo_id = "formaldehyde:photolysis"
reaction(photo_id, "CH2O + hν → products", ["formaldehyde"],
         reaction_type="photochemical", rate_scope="photochemical",
         notes="Absorption, channel quantum yields, and quenching are stored separately. A photolysis rate requires an incident radiation spectrum.")
for label, products in [("I · Radical channel", ["H", "HCO"]), ("II · Molecular channel", ["CO", "H2"])]:
    rows.append({"type": "channel", "id": f"{photo_id}:channel:{products[0]}",
                 "reaction_id": photo_id, "label": label,
                 "products": [{"species_id": s, "coefficient": 1} for s in products],
                 "source_id": source, "pdf_pages": [1002], "references": [calvert2008],
                 "review_status": "transcription_checked", "product_evidence": "explicit_in_source",
                 "notes": "Wavelength-dependent quantum yields are recorded separately for this channel."})

# Keep extraction sources internal. Public references identify publications;
# never relabel a compilation's new fit or average as an original measurement.
publication_links = json.loads(Path("data/curated/publication-links.json").read_text())
secondary_ids = {book["id"], sander["id"], calvert2008["id"]}
for row in rows:
    if row["type"] == "reaction":
        row.setdefault("reaction_type", "equilibrium" if row["rate_scope"] == "equilibrium" else "bimolecular")
    if row["type"] == "observation" and row["kind"] in (
            "absorption_cross_section", "quantum_yield", "stern_volmer_coefficient"):
        row["reaction_id"] = photo_id
    if row["type"] not in ("observation", "channel"):
        continue
    provenance = row.setdefault("provenance", {})
    provenance["source_id"] = row["source_id"]
    provenance["secondary_references"] = [dict(r) for r in row["references"] if r["id"] in secondary_ids]
    public = []
    for reference in row["references"]:
        if reference["id"] in secondary_ids:
            continue
        reference = dict(reference)
        reference["publication_citation"] = " ".join(reference["full_citation_as_extracted"].split())
        if reference["id"] == atkinson["id"]:
            reference["role"] = "evaluation"
        elif row.get("origin") in ("book_compilation", "book_recommendation"):
            reference["role"] = "underlying_study"
        reference.update(publication_links.get(reference["id"], {}))
        public.append(reference)
    row["references"] = public
    row["citation_status"] = (
        "unresolved" if not public else
        "compiled_from_studies" if any(r["role"] == "underlying_study" for r in public) else
        "evaluation" if all(r["role"] == "evaluation" for r in public) else
        "original_publication_identified")
    if not public:
        row["citation_note"] = "Original publication attribution is not yet resolved. This is a compilation-derived record; no original measurement citation is asserted."
    elif row["citation_status"] == "compiled_from_studies":
        row["citation_note"] = "Compiled value or fit; listed studies support the compilation and are not asserted to publish this exact derived value."

# Data records are ordered by entity type so foreign keys are satisfied atomically.
order={"species":0,"reaction":1,"channel":2,"observation":3,"issue":4}
rows.sort(key=lambda r:(order[r["type"]],r["id"]))
OUT.parent.mkdir(parents=True,exist_ok=True)
OUT.write_text("".join(dumps(r)+"\n" for r in rows))
print(json.dumps({"records":len(rows),"output":str(OUT)}))
