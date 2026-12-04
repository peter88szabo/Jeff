use rusqlite::{Connection, OpenFlags, params};
use serde_json::Value;
use std::path::Path;
use unicode_normalization::UnicodeNormalization;

pub fn normalized(text: &str) -> String {
    text.nfkc()
        .flat_map(char::to_lowercase)
        .filter(|c| !c.is_whitespace())
        .collect()
}

pub const REACTION_TYPES: &[(&str, &str)] = &[
    ("all", "All reaction types"),
    ("bimolecular", "Bimolecular"),
    ("unimolecular", "Unimolecular"),
    ("termolecular", "Termolecular"),
    ("photochemical", "Photochemistry"),
    ("equilibrium", "Equilibrium"),
];

pub struct Reactants {
    pub first: String,
    pub second: String,
    pub photon: bool,
}

impl Reactants {
    pub fn parse(query: &str) -> Result<Self, String> {
        if ["→", "⇌", "->", "="]
            .iter()
            .any(|arrow| query.contains(arrow))
        {
            return Err("Enter the reactants, for example methanol + OH. Products are shown after selecting a reaction.".into());
        }
        let mut molecules = vec![];
        let mut photon = false;
        if !query.trim().is_empty() {
            for term in query.split('+') {
                let term = term.trim();
                if term.is_empty() {
                    return Err("Supply a species on each side of +.".into());
                }
                if matches!(normalized(term).as_str(), "hv" | "hν" | "photon" | "light") {
                    if photon {
                        return Err("Specify photon excitation only once.".into());
                    }
                    photon = true;
                } else {
                    molecules.push(term.to_string());
                }
            }
        }
        if molecules.len() > 2 || (photon && molecules.is_empty()) {
            return Err(
                "Search with one or two molecular reactants; add hν for photochemistry.".into(),
            );
        }
        Ok(Self {
            first: molecules.first().cloned().unwrap_or_default(),
            second: molecules.get(1).cloned().unwrap_or_default(),
            photon,
        })
    }
    pub fn explicit_reaction(&self) -> bool {
        !self.second.is_empty() || self.photon
    }
}

pub fn publication_references(value: &Value) -> Vec<&Value> {
    value["references"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|r| {
            !r["id"].as_str().unwrap_or("").ends_with(":book")
                && !matches!(
                    r["role"].as_str().unwrap_or(""),
                    "compilation" | "secondary_compilation"
                )
        })
        .collect()
}

#[derive(Clone, Debug)]
pub struct Record(pub Value);

impl Record {
    pub fn text(&self, key: &str) -> &str {
        self.0[key].as_str().unwrap_or("")
    }
    pub fn number(&self, key: &str) -> Option<f64> {
        self.0[key].as_f64()
    }
    pub fn checked(&self) -> bool {
        self.text("review_status") == "transcription_checked"
    }
    pub fn is_expression(&self) -> bool {
        self.0["expression"].is_object()
    }
    pub fn origin_label(&self) -> String {
        match self.text("origin") {
            "book_recommendation" => "Recommended / compiled value".into(),
            "book_compilation" => "Compiled value".into(),
            "book_rescaled_measurement" => "Rescaled measurement".into(),
            "fit_evaluated_in_book" => "Value calculated from a fit".into(),
            other => other.replace('_', " "),
        }
    }
    pub fn citation(&self) -> String {
        let citations = publication_references(&self.0)
            .into_iter()
            .filter_map(|r| r["label"].as_str())
            .collect::<Vec<_>>()
            .join("; ");
        if citations.is_empty() {
            "Original publication unresolved".into()
        } else {
            citations
        }
    }
    pub fn temperature_label(&self) -> String {
        if let Some(t) = self.number("temperature_K") {
            format!("{t}")
        } else if let (Some(a), Some(b)) = (
            self.number("temperature_min_K"),
            self.number("temperature_max_K"),
        ) {
            format!("{a}–{b}")
        } else {
            "Not specified".into()
        }
    }
    pub fn pressure_label(&self) -> String {
        match self.number("pressure_Pa") {
            Some(p) => format!("{:.1} Torr", p * 760.0 / 101325.0),
            None => "Not specified".into(),
        }
    }
    pub fn value_label(&self) -> String {
        if self.is_expression() {
            "Temperature fit".into()
        } else if let Some(value) = self.number("value") {
            let prefix = match self.text("qualifier") {
                "lt" => "< ",
                "le" => "≤ ",
                "gt" => "> ",
                "ge" => "≥ ",
                "approx" => "≈ ",
                _ => "",
            };
            if let Some(u) = self.0["uncertainty"]["absolute"].as_f64() {
                format!("{prefix}{value:.3e} ± {u:.2e}")
            } else {
                format!("{prefix}{value:.3e}")
            }
        } else {
            "Structured value".into()
        }
    }
    pub fn evaluate(&self, temperature: f64) -> Result<f64, String> {
        if !temperature.is_finite() || temperature <= 0.0 {
            return Err("Enter a positive finite temperature in kelvin.".into());
        }
        if !self.checked() || self.text("qualifier") != "eq" {
            return Err("This expression requires source review.".into());
        }
        let expr = &self.0["expression"];
        if !expr.is_object() {
            return Err("Reported value; no temperature expression.".into());
        }
        let (Some(lo), Some(hi)) = (
            self.number("temperature_min_K"),
            self.number("temperature_max_K"),
        ) else {
            return Err("No documented temperature validity range.".into());
        };
        if temperature < lo || temperature > hi {
            return Err(format!("Outside the documented {lo}–{hi} K range."));
        }
        let form = expr["form"].as_str().unwrap_or("");
        if form != "modified_arrhenius" && form != "sum_arrhenius" {
            return Err("Expression type is not supported.".into());
        }
        let terms: Vec<&Value> = match expr["terms"].as_array() {
            Some(terms) => terms.iter().collect(),
            None => vec![expr],
        };
        let mut value = 0.0;
        for term in terms {
            let get = |key: &str| {
                term[key]
                    .as_f64()
                    .filter(|v| v.is_finite())
                    .ok_or_else(|| format!("Invalid expression parameter {key}"))
            };
            let (a, n, b, t_ref) = (get("A")?, get("n")?, get("B_K")?, get("T_ref_K")?);
            if a <= 0.0 || t_ref <= 0.0 {
                return Err("Invalid Arrhenius prefactor or reference temperature.".into());
            }
            value += a * (temperature / t_ref).powf(n) * (-b / temperature).exp();
        }
        if value.is_finite() && value > 0.0 {
            Ok(value)
        } else {
            Err("Non-finite or non-positive rate.".into())
        }
    }
}

#[derive(Clone)]
pub struct Reaction {
    pub id: String,
    pub label: String,
    pub count: usize,
    pub reaction_type: String,
}

pub struct Database {
    conn: Connection,
    pub observation_count: i64,
    pub reaction_count: i64,
    pub reference_count: i64,
}

impl Database {
    pub fn open(path: &Path) -> Result<Self, String> {
        let conn = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)
            .map_err(|e| format!("Cannot open {}: {e}", path.display()))?;
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .map_err(|e| e.to_string())?;
        if version != 1 {
            return Err(format!(
                "Unsupported database version {version}; expected 1."
            ));
        }
        let count = |sql: &str| -> Result<i64, String> {
            conn.query_row(sql, [], |r| r.get(0))
                .map_err(|e| e.to_string())
        };
        let observation_count = count("SELECT count(*) FROM observations")?;
        let reaction_count = count("SELECT count(*) FROM reactions")?;
        let reference_count = count(
            "SELECT count(DISTINCT bibliography_id) FROM observation_references WHERE role IN ('reported_study','underlying_study','evaluation') AND bibliography_id NOT LIKE '%:book'",
        )?;
        Ok(Self {
            conn,
            observation_count,
            reaction_count,
            reference_count,
        })
    }

    pub fn reactions(
        &self,
        first: &str,
        second: &str,
        reaction_type: &str,
    ) -> Result<Vec<Reaction>, String> {
        if !REACTION_TYPES.iter().any(|(id, _)| *id == reaction_type) {
            return Err("Unknown reaction type".into());
        }
        let first = normalized(first);
        let second = normalized(second);
        let mut query = self.conn.prepare("
            SELECT r.id,r.label,(SELECT count(*) FROM observations o WHERE o.reaction_id=r.id),
              coalesce(json_extract(r.details_json,'$.reaction_type'),'unclassified') AS reaction_type
            FROM reactions r WHERE (?3='all' OR json_extract(r.details_json,'$.reaction_type')=?3)
              AND (?1='' OR EXISTS (SELECT 1 FROM participants p JOIN aliases a ON a.species_id=p.species_id
                   WHERE p.reaction_id=r.id AND p.role='reactant' AND a.normalized=?1))
              AND (?2='' OR EXISTS (SELECT 1 FROM participants p JOIN aliases a ON a.species_id=p.species_id
                   WHERE p.reaction_id=r.id AND p.role='reactant' AND a.normalized=?2))
              AND (?1='' OR ?2='' OR EXISTS (
                   SELECT 1 FROM participants p1 JOIN aliases a1 ON a1.species_id=p1.species_id
                   JOIN participants p2 ON p2.reaction_id=p1.reaction_id AND p2.role='reactant'
                   JOIN aliases a2 ON a2.species_id=p2.species_id
                   WHERE p1.reaction_id=r.id AND p1.role='reactant' AND a1.normalized=?1 AND a2.normalized=?2
                   AND (p1.species_id!=p2.species_id OR p1.coefficient>=2)))
            ORDER BY r.label").map_err(|e| e.to_string())?;
        query
            .query_map(params![first, second, reaction_type], |r| {
                Ok(Reaction {
                    id: r.get(0)?,
                    label: r.get(1)?,
                    count: r.get(2)?,
                    reaction_type: r.get(3)?,
                })
            })
            .map_err(|e| e.to_string())?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())
    }

    fn records(&self, sql: &str, arg: &str) -> Result<Vec<Record>, String> {
        let mut query = self.conn.prepare(sql).map_err(|e| e.to_string())?;
        let strings = query
            .query_map([arg], |r| r.get::<_, String>(0))
            .map_err(|e| e.to_string())?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())?;
        strings
            .into_iter()
            .map(|s| {
                serde_json::from_str(&s)
                    .map(Record)
                    .map_err(|e| e.to_string())
            })
            .collect()
    }
    pub fn reaction_records(&self, reaction: &str) -> Result<Vec<Record>, String> {
        self.records(
            "SELECT data_json FROM observations WHERE reaction_id=? ORDER BY kind,temperature_K,id",
            reaction,
        )
    }
    pub fn properties(&self, species: &str) -> Result<Vec<Record>, String> {
        self.records("SELECT data_json FROM observations o WHERE kind!='rate_coefficient' AND
            (?1='' OR species_id IN (SELECT species_id FROM aliases WHERE normalized=?1)
            OR reaction_id IN (SELECT reaction_id FROM participants p JOIN aliases a ON a.species_id=p.species_id WHERE a.normalized=?1))
            ORDER BY kind,species_id,temperature_K,id", &normalized(species))
    }
    pub fn channels(&self, reaction: &str) -> Result<Vec<Value>, String> {
        Ok(self
            .records(
                "SELECT data_json FROM channels WHERE reaction_id=? ORDER BY label,id",
                reaction,
            )?
            .into_iter()
            .map(|r| r.0)
            .collect())
    }
    pub fn species_name(&self, id: &str) -> String {
        self.conn
            .query_row("SELECT name FROM species WHERE id=?", [id], |r| r.get(0))
            .unwrap_or_else(|_| id.to_string())
    }
    pub fn species_list(&self) -> Result<Vec<(String, String)>, String> {
        let mut query = self
            .conn
            .prepare("SELECT name,coalesce(formula,'') FROM species ORDER BY name")
            .map_err(|e| e.to_string())?;
        query
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))
            .map_err(|e| e.to_string())?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    fn expression() -> Record {
        Record(
            json!({"review_status":"transcription_checked","qualifier":"eq",
            "temperature_min_K":210,"temperature_max_K":300,
            "expression":{"form":"modified_arrhenius","A":2.85e-12,"B_K":345,"n":0,"T_ref_K":1}}),
        )
    }
    #[test]
    fn arrhenius_sign_and_boundaries() {
        let row = expression();
        assert!((row.evaluate(298.).unwrap() / 8.954766554758861e-13 - 1.).abs() < 1e-10);
        assert!(row.evaluate(210.).is_ok());
        assert!(row.evaluate(300.).is_ok());
        for t in [0., -1., 209.9, 301., f64::NAN, f64::INFINITY] {
            assert!(row.evaluate(t).is_err());
        }
    }
    #[test]
    fn conflicts_and_limits_are_not_predictions() {
        let mut row = expression();
        row.0["review_status"] = json!("needs_review");
        assert!(row.evaluate(298.).is_err());
        row.0["review_status"] = json!("transcription_checked");
        row.0["qualifier"] = json!("le");
        assert!(row.evaluate(298.).is_err());
    }
    #[test]
    fn unicode_formula_normalization() {
        assert_eq!(normalized(" CH₃ OH "), "ch3oh");
        assert_eq!(normalized("Cl"), "cl");
    }
    #[test]
    fn combined_reactants_and_photon_queries() {
        let pair = Reactants::parse(" isoprene+OH ").unwrap();
        assert_eq!((&*pair.first, &*pair.second), ("isoprene", "OH"));
        assert!(pair.explicit_reaction());
        assert!(!Reactants::parse("OH").unwrap().explicit_reaction());
        assert!(!Reactants::parse("").unwrap().explicit_reaction());
        let photo = Reactants::parse("hν + CH₂O").unwrap();
        assert_eq!(photo.first, "CH₂O");
        assert!(photo.photon && photo.explicit_reaction());
        for invalid in [
            "OH +",
            "+ OH",
            "A + B + C",
            "hν",
            "CH2O + hv + light",
            "A -> B",
        ] {
            assert!(Reactants::parse(invalid).is_err(), "{invalid}");
        }
    }
    #[test]
    fn citations_never_substitute_the_source_book_for_a_publication() {
        let row = Record(json!({"references":[
            {"id":"source:book","label":"Source book"},
            {"id":"secondary","label":"Compilation","role":"compilation"},
            {"id":"primary","label":"Original authors (2005)","role":"reported_study"}
        ]}));
        assert_eq!(row.citation(), "Original authors (2005)");
        assert_eq!(publication_references(&row.0).len(), 1);
        assert_eq!(
            Record(json!({"references":[]})).citation(),
            "Original publication unresolved"
        );
    }
    #[test]
    fn either_reactant_and_same_species_aliases() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(include_str!("../src/jeff/schema.sql"))
            .unwrap();
        conn.execute_batch("
            INSERT INTO species VALUES ('methanol','methanol','CH4O',NULL,NULL,'unverified','{}');
            INSERT INTO species VALUES ('OH','OH','HO',NULL,NULL,'unverified','{}');
            INSERT INTO aliases VALUES ('methanol','methanol','methanol'),('methanol','CH3OH','ch3oh'),('OH','OH','oh');
            INSERT INTO reactions VALUES ('r','OH + CH3OH','gas',0,'total','{}');
            INSERT INTO participants VALUES ('r','methanol','reactant',1),('r','OH','reactant',1);
        ").unwrap();
        let db = Database {
            conn,
            observation_count: 0,
            reaction_count: 0,
            reference_count: 0,
        };
        assert_eq!(db.reactions("methanol", "OH", "all").unwrap().len(), 1);
        assert_eq!(db.reactions("OH", "CH₃OH", "all").unwrap().len(), 1);
        assert_eq!(db.reactions("methanol", "CH3OH", "all").unwrap().len(), 0);
    }
}
