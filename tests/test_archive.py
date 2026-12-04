import gzip
import json
import math
import tempfile
import unittest
from pathlib import Path

from jeff.archive import bibliography_entries, connect, inventory_items, read_pages
from jeff.data import evaluate, export_ml, import_records, parse_reactants, reaction_results, validate_observation
from jeff.geometry import normalize_geometry

ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / "data/curated/calvert2011.jsonl"


class ArchiveTests(unittest.TestCase):
    def test_geometry_retains_control_glyphs_coordinates_and_blank_pages(self):
        with tempfile.TemporaryDirectory() as d:
            src,out=Path(d)/"words.xhtml",Path(d)/"words.jsonl.gz"
            src.write_text('<doc><page width="10" height="20"></page><page width="30" height="40">'
                           '<line><word xMin="1" yMin="2" xMax="3" yMax="4">\x03H&amp;O</word></line></page></doc>')
            result=normalize_geometry(src,out,2)
            with gzip.open(out,"rt") as f:pages=[json.loads(line) for line in f]
            self.assertEqual(result["words"],1)
            self.assertEqual(pages[0]["words"],[])
            self.assertEqual(pages[1]["words"],[[1.,2.,3.,4.,1,"\x03H&O"]])
    def test_blank_first_page_and_last_page_are_not_shifted(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "text.txt"
            path.write_text("\fsecond page\fthird page\f")
            self.assertEqual(read_pages(path), ["", "second page", "third page"])

    def test_bibliography_crosses_pages_without_headers(self):
        pages = [
            "References\n\nAlpha, A., and B. Beta\n",
            "1392   References\n\n     (2001), A title, Journal, 3, 10–20.\nBeta, B. (2002), Next reference.\n",
        ]
        entries = bibliography_entries(pages, 1, 2, "book")
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["year_label"], "2001")
        self.assertEqual(entries[0]["pdf_page_start"], 1)
        self.assertEqual(entries[0]["pdf_page_end"], 2)
        self.assertNotIn("References", entries[0]["raw_text"])

    def test_inventory_does_not_promote_numbers_to_measurements(self):
        meta = {"id": "test", "bibliography_pdf_pages": [2,2],
                "appendix_pdf_pages": [3,3], "content_last_pdf_page": 1}
        items = list(inventory_items(["Table II-B-1. Rate constants\n1.0 ± 0.1 298\n"], meta))
        self.assertEqual(items[0]["kind"], "table")
        self.assertTrue(all("value" not in item and "temperature_K" not in item for item in items))


class CuratedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [json.loads(line) for line in CURATED.read_text().splitlines()]
        cls.observations = {r["id"]: r for r in cls.rows if r["type"] == "observation"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = connect(Path(self.tmp.name) / "test.sqlite")
        # A synthetic archive supplies FK targets. The numerical seed is the
        # committed reviewed data, so tests require no proprietary PDF.
        with self.con:
            self.con.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?)",
                ("calvert2011", "Fixture source", 2011, "", "test", "", 1634, "{}"))
            for page in {r["pdf_page"] for r in self.observations.values()}:
                self.con.execute("""INSERT INTO pages
                    (source_id,pdf_page,printed_page,text_zlib,text_sha256,character_count,flags_json)
                    VALUES (?,?,?,?,?,?,?)""", ("calvert2011",page,str(page-15),b"","test",0,"[]"))
            refs = {}
            for row in self.rows:
                for ref in row.get("references", []):
                    refs[ref["id"]] = ref
            for id, ref in refs.items():
                self.con.execute("INSERT INTO bibliography VALUES (?,?,?,?,?,?,?,?)",
                    (id,"calvert2011","Fixture","2000",ref.get("full_citation_as_extracted",ref["label"]),1,1,"unreviewed"))
        import_records(self.con, CURATED)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_import_is_idempotent_and_references_resolve(self):
        before=self.con.execute("SELECT count(*) FROM observations").fetchone()[0]
        import_records(self.con,CURATED)
        self.assertEqual(before,509)
        self.assertEqual(self.con.execute("SELECT count(*) FROM observations").fetchone()[0],before)
        self.assertEqual(self.con.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_query_either_reactant_and_alias_with_all_records(self):
        by_name=reaction_results(self.con,"methanol","OH",298)
        by_formula=reaction_results(self.con,"OH","CH3OH",298)
        self.assertEqual(len(by_name),1)
        self.assertEqual([x["id"] for x in by_name[0]["records"]],[x["id"] for x in by_formula[0]["records"]])
        self.assertEqual(len(by_name[0]["channels"]),2)
        self.assertTrue(all(row["bibliography"] for row in by_name[0]["records"]))
        self.assertEqual(reaction_results(self.con,"methanol","methanol"),[])
        self.assertEqual(reaction_results(self.con,"methanol","CH₃OH"),[])
        self.assertEqual(reaction_results(self.con,"missing compound"),[])

    def test_arrhenius_sign_and_range(self):
        row=self.observations["recommended:methanol:OH:atmospheric"]
        self.assertAlmostEqual(evaluate(row,298)/8.954766554758861e-13,1.)
        wide=self.observations["recommended:methanol:OH:wide"]
        self.assertGreater(evaluate(wide,298),wide["expression"]["A"]*298**2)
        for invalid in [0,-5,301,float("nan"),float("inf")]:
            with self.assertRaises(ValueError):evaluate(row,invalid)
        with self.assertRaises(ValueError):evaluate(self.observations["fit:methanol:Cl:Garzon2006"],298)
        with self.assertRaises(ValueError):evaluate(self.observations["methanol:NO3:Wallington1987:01"],298)

    def test_combined_search_and_reaction_type_filters(self):
        combined = reaction_results(self.con, "OH+CH₃OH", reaction_type="bimolecular")
        separate = reaction_results(self.con, "methanol", "OH")
        self.assertEqual(combined, separate)
        self.assertEqual(len(reaction_results(self.con, "methanol")), 3)
        self.assertEqual(reaction_results(self.con, "methanol", reaction_type="photochemical"), [])
        self.assertEqual(reaction_results(self.con, "isoprene + OH"), [])
        self.assertEqual(reaction_results(self.con, "", reaction_type="unimolecular"), [])
        equilibrium = reaction_results(self.con, "NO3 + NO2", reaction_type="equilibrium")
        self.assertEqual(len(equilibrium), 1)
        self.assertEqual({r["kind"] for r in equilibrium[0]["records"]}, {"equilibrium_constant"})
        self.assertEqual(len(reaction_results(self.con, "", reaction_type="bimolecular")), 6)
        for invalid in ["methanol +", "OH ++ methanol", "A+B+C", "hν", "CH2O + hv + light", "A -> B"]:
            with self.assertRaises(ValueError): parse_reactants(invalid)
        with self.assertRaises(ValueError):
            reaction_results(self.con, "CH2O + hv", reaction_type="bimolecular")

    def test_photochemistry_has_products_and_all_associated_quantities(self):
        photo = reaction_results(self.con, "formaldehyde + hν")
        self.assertEqual(photo, reaction_results(self.con, "CH2O", reaction_type="photochemical"))
        self.assertEqual(len(photo), 1)
        self.assertEqual(len(photo[0]["records"]), 325)
        self.assertEqual({r["kind"] for r in photo[0]["records"]},
                         {"absorption_cross_section", "quantum_yield", "stern_volmer_coefficient"})
        self.assertEqual({tuple(p["species_id"] for p in c["products"]) for c in photo[0]["channels"]},
                         {("H", "HCO"), ("CO", "H2")})
        oh = reaction_results(self.con, "methanol + OH")[0]
        self.assertIn("product_yield", {r["kind"] for r in oh["records"]})

    def test_publications_are_separate_from_compilation_provenance(self):
        for row in self.rows:
            if row["type"] not in ("observation", "channel"):
                continue
            for ref in row["references"]:
                self.assertFalse(ref["id"].endswith(":book"))
                self.assertNotIn(ref["label"], ("Calvert (2008)", "Sander (1999)"))
                self.assertTrue(ref["publication_citation"])
                if "doi" in ref:
                    self.assertTrue(ref["doi"].startswith("10."))
                    self.assertTrue(ref["metadata_source"].startswith("https://"))
            if not row["references"]:
                self.assertEqual(row["citation_status"], "unresolved")
                self.assertTrue(row["provenance"]["secondary_references"])
        fit = self.observations["recommended:methanol:OH:wide"]
        self.assertEqual(fit["citation_status"], "compiled_from_studies")
        self.assertTrue(all(r["role"] == "underlying_study" for r in fit["references"]))
        quantum = self.observations["quantum:formaldehyde:II:250"]
        self.assertEqual(quantum["references"], [])
        self.assertEqual(quantum["provenance"]["secondary_references"][0]["label"], "Calvert (2008)")
        invalid = {**quantum, "provenance": {}}
        with self.assertRaises(ValueError): validate_observation(invalid)

    def test_pressure_unit_conversion_and_missing_pressure(self):
        row=self.observations["methoxymethyl:O2:1:01"]
        self.assertAlmostEqual(row["pressure_Pa"],99991.77631578948)
        self.assertIsNone(self.observations["methanol:OH:Dillon2005:01"]["pressure_Pa"])
        self.assertIsNone(self.observations["methanol:Cl:Michael1979a"]["temperature_K"])

    def test_missing_quantum_yield_is_not_zero_and_real_zero_is_retained(self):
        self.assertNotIn("quantum:formaldehyde:II:240",self.observations)
        self.assertEqual(self.observations["quantum:formaldehyde:II:360"]["value"],0)
        self.assertEqual(self.observations["quantum:formaldehyde:II:250"]["value"],.48)
        self.assertIsNone(self.observations["quantum:formaldehyde:II:360"]["temperature_K"])
        self.assertEqual(self.observations["quantum:formaldehyde:II:360"]["pressure_Pa"],101325)

    def test_complete_absorption_wavelength_axis_and_scale(self):
        spectral=[r for r in self.observations.values() if r["kind"]=="absorption_cross_section"]
        self.assertEqual(sorted(r["coordinates"]["wavelength"]["value"] for r in spectral),list(range(226,376)))
        self.assertAlmostEqual(self.observations["spectrum:formaldehyde:304"]["value"]/7.23e-20,1.)
        self.assertAlmostEqual(self.observations["henry:methanol:sander1999"]["normalized_si"]["value"],200000/101325)

    def test_ml_export_excludes_limits_recommendations_fits_and_models(self):
        target=Path(self.tmp.name)/"training.jsonl"
        count=export_ml(self.con,target)
        rows=[json.loads(x) for x in target.read_text().splitlines()]
        self.assertGreater(count,100)
        for row in rows:
            self.assertIn(row["origin"],["measurement","book_rescaled_measurement"])
            self.assertEqual(row["qualifier"],"eq")
            self.assertFalse(row.get("expression"))
            self.assertIsNotNone(row["temperature_K"])
            self.assertIn("study_group",row["ml"])
            self.assertIn("structure_group",row["ml"])
        self.assertFalse(any("Hägele" in row["id"] or "Meier" in row["id"] for row in rows))

    def test_failed_import_rolls_back_existing_record_changes(self):
        species=next(r for r in self.rows if r["type"]=="species")
        modified={**species,"name":"should roll back"}
        invalid={**next(iter(self.observations.values())),"id":"bad-reference",
                 "references":[{"id":"nonexistent","label":"missing"}]}
        path=Path(self.tmp.name)/"invalid.jsonl"
        path.write_text(json.dumps(modified)+"\n"+json.dumps(invalid)+"\n")
        with self.assertRaises(Exception):import_records(self.con,path)
        actual=self.con.execute("SELECT name FROM species WHERE id=?",(species["id"],)).fetchone()[0]
        self.assertEqual(actual,species["name"])

    def test_nonfinite_values_are_rejected(self):
        row=dict(next(iter(self.observations.values())))
        for value in [float("nan"),float("inf"),-1.]:
            row.update(kind="rate_coefficient",value=value)
            with self.assertRaises(ValueError):validate_observation(row)

    def test_system_level_quantities_need_no_fictitious_species(self):
        row=dict(next(iter(self.observations.values())))
        row.update(id="global-budget",species_id=None,reaction_id=None,
                   subject="global tropospheric oxygenates",kind="emission_rate",value=10,unit="Tg yr^-1")
        path=Path(self.tmp.name)/"budget.jsonl"
        path.write_text(json.dumps(row)+"\n")
        import_records(self.con,path)
        self.assertEqual(self.con.execute("SELECT value FROM observations WHERE id='global-budget'").fetchone()[0],10)


if __name__=="__main__":
    unittest.main()
