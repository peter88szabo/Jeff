PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, year INTEGER NOT NULL,
    doi TEXT, pdf_sha256 TEXT NOT NULL, pdf_path TEXT NOT NULL,
    page_count INTEGER NOT NULL, metadata_json TEXT NOT NULL CHECK(json_valid(metadata_json))
);
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    pdf_page INTEGER NOT NULL CHECK(pdf_page > 0), printed_page TEXT,
    text_zlib BLOB NOT NULL, text_sha256 TEXT NOT NULL, character_count INTEGER NOT NULL,
    flags_json TEXT NOT NULL CHECK(json_valid(flags_json)),
    UNIQUE(source_id, pdf_page)
);
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    source_id UNINDEXED, pdf_page UNINDEXED, body, tokenize='unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS bibliography (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    first_author TEXT, year_label TEXT, raw_text TEXT NOT NULL,
    pdf_page_start INTEGER NOT NULL, pdf_page_end INTEGER NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'unreviewed'
);
CREATE INDEX IF NOT EXISTS bibliography_author_year ON bibliography(first_author, year_label);
CREATE TABLE IF NOT EXISTS inventory (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    pdf_page INTEGER NOT NULL, line_start INTEGER NOT NULL, line_end INTEGER NOT NULL,
    kind TEXT NOT NULL, label TEXT, caption TEXT NOT NULL, categories_json TEXT NOT NULL,
    context_zlib BLOB NOT NULL, review_status TEXT NOT NULL DEFAULT 'unreviewed',
    FOREIGN KEY(source_id, pdf_page) REFERENCES pages(source_id, pdf_page)
);
CREATE INDEX IF NOT EXISTS inventory_kind ON inventory(kind, source_id, pdf_page);
CREATE TABLE IF NOT EXISTS species (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, formula TEXT,
    smiles TEXT, inchikey TEXT, structure_status TEXT NOT NULL DEFAULT 'unverified',
    details_json TEXT NOT NULL CHECK(json_valid(details_json))
);
CREATE TABLE IF NOT EXISTS aliases (
    species_id TEXT NOT NULL REFERENCES species(id), alias TEXT NOT NULL,
    normalized TEXT NOT NULL, PRIMARY KEY(species_id, normalized)
);
CREATE INDEX IF NOT EXISTS aliases_lookup ON aliases(normalized);
CREATE TABLE IF NOT EXISTS reactions (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, phase TEXT NOT NULL,
    reversible INTEGER NOT NULL CHECK(reversible IN (0,1)),
    rate_scope TEXT NOT NULL, details_json TEXT NOT NULL CHECK(json_valid(details_json))
);
CREATE TABLE IF NOT EXISTS participants (
    reaction_id TEXT NOT NULL REFERENCES reactions(id), species_id TEXT NOT NULL REFERENCES species(id),
    role TEXT NOT NULL CHECK(role IN ('reactant','product','collider')),
    coefficient REAL NOT NULL CHECK(coefficient > 0),
    PRIMARY KEY(reaction_id, species_id, role)
);
CREATE INDEX IF NOT EXISTS participant_lookup ON participants(species_id, role);
CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY, reaction_id TEXT NOT NULL REFERENCES reactions(id),
    label TEXT NOT NULL, data_json TEXT NOT NULL CHECK(json_valid(data_json))
);
-- Every quantity, spectrum, fitted expression, ratio, and property uses this
-- extensible observation envelope. Coordinates/conditions remain explicit JSON.
CREATE TABLE IF NOT EXISTS observations (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL,
    species_id TEXT REFERENCES species(id), reaction_id TEXT REFERENCES reactions(id),
    source_id TEXT NOT NULL REFERENCES sources(id), pdf_page INTEGER NOT NULL,
    table_label TEXT, value REAL, unit TEXT NOT NULL,
    temperature_K REAL CHECK(temperature_K > 0),
    temperature_min_K REAL CHECK(temperature_min_K > 0),
    temperature_max_K REAL CHECK(temperature_max_K > 0),
    pressure_Pa REAL CHECK(pressure_Pa >= 0),
    qualifier TEXT NOT NULL CHECK(qualifier IN ('eq','lt','le','gt','ge','approx','range')),
    origin TEXT NOT NULL, review_status TEXT NOT NULL,
    study_id TEXT NOT NULL, data_json TEXT NOT NULL CHECK(json_valid(data_json)),
    FOREIGN KEY(source_id, pdf_page) REFERENCES pages(source_id, pdf_page),
    CHECK(species_id IS NOT NULL OR reaction_id IS NOT NULL OR json_extract(data_json,'$.subject') IS NOT NULL),
    CHECK(temperature_min_K IS NULL OR temperature_max_K IS NULL OR temperature_min_K <= temperature_max_K)
);
CREATE INDEX IF NOT EXISTS observations_reaction ON observations(reaction_id, kind);
CREATE INDEX IF NOT EXISTS observations_species ON observations(species_id, kind);
CREATE TABLE IF NOT EXISTS observation_references (
    observation_id TEXT NOT NULL REFERENCES observations(id),
    bibliography_id TEXT NOT NULL REFERENCES bibliography(id),
    citation_label TEXT NOT NULL, role TEXT NOT NULL,
    PRIMARY KEY(observation_id, bibliography_id, role)
);
CREATE TABLE IF NOT EXISTS issues (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    pdf_page INTEGER NOT NULL, severity TEXT NOT NULL, description TEXT NOT NULL,
    data_json TEXT NOT NULL CHECK(json_valid(data_json))
);
PRAGMA user_version = 1;
