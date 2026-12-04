mod store;

use eframe::egui::{self, Color32, RichText, Stroke, Vec2, pos2};
use serde_json::Value;
use std::path::PathBuf;
use store::{Database, REACTION_TYPES, Reactants, Reaction, Record, publication_references};

const TEAL: Color32 = Color32::from_rgb(72, 215, 187);
const GOLD: Color32 = Color32::from_rgb(244, 189, 96);
const MUTED: Color32 = Color32::from_rgb(151, 169, 191);

struct App {
    db: Option<Database>,
    error: String,
    query: String,
    reaction_type: String,
    quantity_kind: String,
    temperature: String,
    reactions: Vec<Reaction>,
    selected: Option<usize>,
    records: Vec<Record>,
    channels: Vec<Value>,
    properties: Vec<Record>,
    species: Vec<(String, String)>,
    tab: usize,
    show_fits: bool,
    screenshot: Option<PathBuf>,
    frames: u32,
}

impl App {
    fn new(
        db_path: PathBuf,
        screenshot: Option<PathBuf>,
        tab: usize,
        query: String,
        reaction_type: String,
    ) -> Self {
        let (db, error) = match Database::open(&db_path) {
            Ok(db) => (Some(db), String::new()),
            Err(e) => (None, e),
        };
        let mut app = Self {
            db,
            error,
            query,
            reaction_type,
            quantity_kind: "all".into(),
            temperature: "298".into(),
            reactions: vec![],
            selected: None,
            records: vec![],
            channels: vec![],
            properties: vec![],
            species: vec![],
            tab,
            show_fits: false,
            screenshot,
            frames: 0,
        };
        if let Some(db) = &app.db {
            match db.species_list() {
                Ok(v) => app.species = v,
                Err(e) => app.error = e,
            }
        }
        app.search();
        app
    }

    fn search(&mut self) {
        self.selected = None;
        self.reactions.clear();
        self.records.clear();
        self.channels.clear();
        self.properties.clear();
        self.quantity_kind = "all".into();
        let Some(db) = &self.db else { return };
        self.error.clear();
        let parsed = match Reactants::parse(&self.query) {
            Ok(p) => p,
            Err(e) => {
                self.error = e;
                return;
            }
        };
        if parsed.photon && !matches!(self.reaction_type.as_str(), "all" | "photochemical") {
            self.error = "Photon excitation conflicts with the selected reaction type. Choose Photochemistry or All reaction types.".into();
            return;
        }
        let kind = if parsed.photon {
            "photochemical"
        } else {
            &self.reaction_type
        };
        match db.reactions(&parsed.first, &parsed.second, kind) {
            Ok(v) => self.reactions = v,
            Err(e) => {
                self.error = e;
                return;
            }
        }
        match db.properties(&parsed.first) {
            Ok(v) => self.properties = v,
            Err(e) => self.error = e,
        }
        // A species search always waits for the user's choice, even with one hit.
        if parsed.explicit_reaction() && self.reactions.len() == 1 {
            self.selected = Some(0);
            self.select_reaction();
        }
    }

    fn select_reaction(&mut self) {
        self.records.clear();
        self.channels.clear();
        self.quantity_kind = "all".into();
        let Some(index) = self.selected else { return };
        let (Some(db), Some(rxn)) = (&self.db, self.reactions.get(index)) else {
            return;
        };
        match db.reaction_records(&rxn.id) {
            Ok(v) => self.records = v,
            Err(e) => self.error = e,
        }
        match db.channels(&rxn.id) {
            Ok(v) => self.channels = v,
            Err(e) => self.error = e,
        }
    }

    fn heading(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.label(RichText::new("JEFF").size(30.).strong().color(TEAL));
            ui.add_space(12.);
            ui.vertical(|ui| {
                ui.label(
                    RichText::new("Chemical reaction & property atlas")
                        .size(18.)
                        .strong(),
                );
                ui.label(
                    RichText::new("Reactions, measured data, products, and original publications")
                        .color(MUTED),
                );
            });
        });
        ui.add_space(12.);
        if let Some(db) = &self.db {
            ui.horizontal_wrapped(|ui| {
                for (n, label) in [
                    (db.reaction_count, "reactions"),
                    (db.observation_count, "data records"),
                    (db.reference_count, "linked publications"),
                ] {
                    ui.label(RichText::new(format!("{n}")).color(TEAL).strong());
                    ui.label(label);
                    ui.add_space(12.);
                }
            });
        }
        ui.add_space(12.);
        ui.horizontal(|ui| {
            ui.selectable_value(&mut self.tab, 0, "Reactions");
            ui.selectable_value(&mut self.tab, 1, "Properties & other quantities");
        });
        ui.separator();
    }

    fn search_bar(&mut self, ui: &mut egui::Ui) {
        let mut search = false;
        ui.horizontal_wrapped(|ui| {
            ui.label(if self.tab == 0 {
                "Reactants"
            } else {
                "Species"
            });
            let input = ui.add(
                egui::TextEdit::singleline(&mut self.query)
                    .desired_width(330.)
                    .hint_text("methanol, CH3OH + OH, formaldehyde + hν"),
            );
            search |= ui.button(RichText::new("Search").color(TEAL)).clicked()
                || (input.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)));
            if ui.button("All available").clicked() {
                self.query.clear();
                search = true;
            }
            if self.tab == 0 {
                egui::ComboBox::from_id_salt("reaction_type")
                    .selected_text(
                        REACTION_TYPES
                            .iter()
                            .find(|(id, _)| *id == self.reaction_type)
                            .map(|(_, label)| *label)
                            .unwrap_or("All reaction types"),
                    )
                    .show_ui(ui, |ui| {
                        for (id, label) in REACTION_TYPES {
                            search |= ui
                                .selectable_value(&mut self.reaction_type, (*id).into(), *label)
                                .changed();
                        }
                    });
            }
        });
        if search {
            self.search();
        }
        let mut chosen = None;
        egui::CollapsingHeader::new("Available species").show(ui, |ui| {
            ui.label("Names and formulas are accepted. A shared formula may match more than one structure.");
            ui.horizontal_wrapped(|ui| {
                for (name, formula) in &self.species {
                    if ui.small_button(format!("{name} ({formula})")).clicked() { chosen = Some(name.clone()); }
                }
            });
        });
        if let Some(name) = chosen {
            self.query = name;
            self.search();
        }
        ui.label(RichText::new("Coverage is incomplete. An absent result means no matching data have been imported yet.").small().color(MUTED));
        if !self.error.is_empty() {
            ui.colored_label(GOLD, &self.error);
        }
        ui.add_space(8.);
    }

    fn reactions_ui(&mut self, ui: &mut egui::Ui) {
        self.search_bar(ui);
        if self.reactions.is_empty() {
            ui.heading("No matching reactions in the current dataset.");
            ui.label("Try another reactant or reaction-type filter.");
            return;
        }
        ui.label(
            RichText::new(format!(
                "{} matching reactions · select one to inspect its data",
                self.reactions.len()
            ))
            .strong(),
        );
        let mut chosen = None;
        egui::ScrollArea::vertical()
            .id_salt("reaction_list")
            .max_height(175.)
            .show(ui, |ui| {
                for (i, rxn) in self.reactions.iter().enumerate() {
                    if ui
                        .selectable_label(
                            self.selected == Some(i),
                            format!(
                                "{}    ·    {}    ·    {} records",
                                rxn.label, rxn.reaction_type, rxn.count
                            ),
                        )
                        .clicked()
                    {
                        chosen = Some(i);
                    }
                }
            });
        if let Some(index) = chosen {
            self.selected = Some(index);
            self.select_reaction();
        }
        let Some(index) = self.selected else {
            ui.add_space(20.);
            ui.label(
                RichText::new(
                    "Choose a reaction above to see rates, products, conditions, and publications.",
                )
                .color(TEAL),
            );
            return;
        };
        ui.separator();
        ui.heading(&self.reactions[index].label);
        let temperature = self
            .temperature
            .trim()
            .parse::<f64>()
            .ok()
            .filter(|v| v.is_finite() && *v > 0.);
        if self.records.iter().any(Record::is_expression) {
            ui.horizontal(|ui| {
                ui.label("Evaluate temperature expressions at");
                ui.add(egui::TextEdit::singleline(&mut self.temperature).desired_width(65.));
                ui.label("K · within the reported validity range");
            });
            if temperature.is_none() {
                ui.colored_label(GOLD, "Enter a positive temperature in kelvin.");
            }
        }
        let kinetic: Vec<_> = self
            .records
            .iter()
            .filter(|r| r.text("kind") == "rate_coefficient")
            .cloned()
            .collect();
        if !kinetic.is_empty() {
            ui.label(
                RichText::new(
                    "Total reaction rates; product-channel yields are listed separately.",
                )
                .color(MUTED),
            );
            for record in kinetic
                .iter()
                .filter(|r| r.is_expression() && r.text("origin") == "book_recommendation")
            {
                if let Some(t) = temperature {
                    match record.evaluate(t) {
                        Ok(k) => {
                            ui.colored_label(
                                TEAL,
                                format!(
                                    "At {t} K: k = {k:.3e} {} · {} · {}",
                                    record.text("unit"),
                                    record.origin_label(),
                                    record.citation()
                                ),
                            );
                        }
                        Err(e) => {
                            ui.colored_label(GOLD, e);
                        }
                    }
                }
            }
            ui.checkbox(
                &mut self.show_fits,
                "Show individual study fits on the plot",
            );
            plot(ui, &kinetic, self.show_fits);
        }
        if self.reactions[index].reaction_type == "photochemical" {
            ui.label("Absorption cross sections, quantum yields, and quenching coefficients are separate quantities. A photolysis rate also requires the incident radiation spectrum.");
        }
        egui::CollapsingHeader::new("Products and channels")
            .default_open(true)
            .show(ui, |ui| {
                if self.channels.is_empty() {
                    ui.label("Product-channel data have not yet been imported for this reaction.");
                }
                for channel in &self.channels {
                    let products = channel["products"]
                        .as_array()
                        .into_iter()
                        .flatten()
                        .map(|p| {
                            let id = p["species_id"].as_str().unwrap_or("");
                            self.db
                                .as_ref()
                                .map(|db| db.species_name(id))
                                .unwrap_or_else(|| id.into())
                        })
                        .collect::<Vec<_>>()
                        .join(" + ");
                    ui.label(
                        RichText::new(format!(
                            "{} → {products}",
                            channel["label"].as_str().unwrap_or("")
                        ))
                        .strong(),
                    );
                    ui.label(channel["notes"].as_str().unwrap_or(""));
                    publication_details(ui, channel);
                }
            });
        ui.add_space(8.);
        let kinds: std::collections::BTreeSet<_> = self
            .records
            .iter()
            .map(|r| r.text("kind").to_string())
            .collect();
        ui.horizontal(|ui| {
            ui.heading(format!("{} data records", self.records.len()));
            egui::ComboBox::from_id_salt("quantity_kind")
                .selected_text(self.quantity_kind.replace('_', " "))
                .show_ui(ui, |ui| {
                    ui.selectable_value(&mut self.quantity_kind, "all".into(), "All quantities");
                    for kind in kinds {
                        ui.selectable_value(
                            &mut self.quantity_kind,
                            kind.clone(),
                            kind.replace('_', " "),
                        );
                    }
                });
        });
        ui.label(RichText::new("Expand a record for units, temperature, pressure, uncertainty, and original publication details.").small().color(MUTED));
        for record in self
            .records
            .iter()
            .filter(|r| self.quantity_kind == "all" || r.text("kind") == self.quantity_kind)
        {
            record_card(ui, record, temperature);
        }
    }

    fn properties_ui(&mut self, ui: &mut egui::Ui) {
        self.search_bar(ui);
        ui.heading(format!("{} stored quantities", self.properties.len()));
        ui.label("Henry constants, equilibrium data, spectra, quantum yields, isotope effects, and other quantities retain their own units and definitions.");
        if self.properties.is_empty() {
            ui.label("No imported properties match this species.");
        }
        for record in &self.properties {
            record_card(ui, record, None);
        }
    }
}

fn publication_details(ui: &mut egui::Ui, value: &Value) {
    let references = publication_references(value);
    if references.is_empty() {
        ui.colored_label(GOLD, "Original publication attribution not yet resolved.");
    } else if let Some(note) = value["citation_note"].as_str() {
        ui.label(RichText::new(note).small().color(MUTED));
    }
    for reference in references {
        ui.label(
            reference["publication_citation"]
                .as_str()
                .or_else(|| reference["full_citation_as_extracted"].as_str())
                .unwrap_or_else(|| reference["label"].as_str().unwrap_or("")),
        );
        if let Some(role) = reference["role"].as_str() {
            ui.label(RichText::new(role.replace('_', " ")).small().color(MUTED));
        }
        if let Some(doi) = reference["doi"]
            .as_str()
            .filter(|d| d.starts_with("10.") && !d.contains(char::is_whitespace))
        {
            ui.hyperlink_to(
                format!("Original publication · DOI {doi}"),
                format!("https://doi.org/{doi}"),
            );
        }
    }
}

fn record_card(ui: &mut egui::Ui, r: &Record, temperature: Option<f64>) {
    let entity = r.0["species_id"]
        .as_str()
        .or_else(|| r.0["reaction_id"].as_str())
        .unwrap_or("");
    let coordinates = r.0["coordinates"]
        .as_object()
        .map(|m| {
            m.iter()
                .map(|(key, value)| {
                    format!(
                        "{key}: {} {}",
                        value["value"],
                        value["unit"].as_str().unwrap_or("")
                    )
                })
                .collect::<Vec<_>>()
                .join(", ")
        })
        .unwrap_or_default();
    let quantity = r.text("kind").replace('_', " ");
    let process = r.0["conditions"]["primary_process"].as_str().unwrap_or("");
    let title = format!(
        "{} {}  |  {}  |  {} K  |  {}{}{}",
        r.value_label(),
        r.text("unit"),
        if coordinates.is_empty() {
            quantity
        } else {
            format!("{quantity} · {coordinates}")
        },
        r.temperature_label(),
        r.citation(),
        if process.is_empty() {
            String::new()
        } else {
            format!(" · {process}")
        },
        if !r.checked() { " · NEEDS REVIEW" } else { "" }
    );
    egui::CollapsingHeader::new(title).id_salt(r.text("id")).show(ui,|ui|{
        ui.horizontal_wrapped(|ui|{
            ui.label(RichText::new(entity).strong());
            ui.label(format!("Unit: {}",r.text("unit")));
            ui.label(format!("Pressure: {}",r.pressure_label()));
            ui.label(format!("Evidence: {}",r.origin_label()));
            ui.colored_label(if r.checked(){TEAL}else{GOLD},
                if r.checked(){"Transcription checked"}else{"Source conflict · review needed"});
        });
        if r.is_expression() {
            let ex=&r.0["expression"];
            ui.label(format!("A = {}   n = {}   B = {} K   T_ref = {} K",ex["A"],ex["n"],ex["B_K"],ex["T_ref_K"]));
            let symbol=if r.text("kind")=="equilibrium_constant" {"K"} else {"k"};
            ui.label(format!("{symbol} = A × (T / T_ref)^n × exp(−B / T)"));
            if let Some(t)=temperature {
                match r.evaluate(t) {
                    Ok(value)=>{ui.colored_label(TEAL,format!("Calculated at {t} K: {value:.5e} {}",r.text("unit")));}
                    Err(e)=>{ui.colored_label(GOLD,e);}
                }
            }
        }
        for key in ["definition","convention","method","notes"] {
            if !r.text(key).is_empty(){ui.label(format!("{}: {}",key,r.text(key)));}
        }
        if let Some(conditions)=r.0["conditions"].as_object() {
            ui.label(format!("Conditions: {}",serde_json::to_string(conditions).unwrap_or_default()));
        }
        if let Some(u)=r.0.get("uncertainty") {ui.label(format!("Reported uncertainty: {u}"));}
        if !coordinates.is_empty(){ui.label(format!("Coordinates: {coordinates}"));}
        ui.separator();
        publication_details(ui, &r.0);
        ui.label(RichText::new("Numerical transcription checked; original-paper values have not been independently verified.").small().color(MUTED));
        if ui.small_button("Copy complete record as JSON").clicked(){
            ui.ctx().copy_text(serde_json::to_string_pretty(&r.0).unwrap_or_default());
        }
    });
}

fn plot(ui: &mut egui::Ui, records: &[Record], show_fits: bool) {
    if records
        .iter()
        .any(|r| r.text("unit") != "cm^3 molecule^-1 s^-1")
    {
        ui.label("These records use other rate dimensions; inspect their explicit units below.");
        return;
    }
    let points: Vec<_> = records
        .iter()
        .filter(|r| {
            r.checked()
                && !r.is_expression()
                && r.text("qualifier") == "eq"
                && matches!(
                    r.text("origin"),
                    "measurement" | "book_rescaled_measurement"
                )
        })
        .filter_map(|r| Some((r.number("temperature_K")?, r.number("value")?, r)))
        .filter(|(_, k, _)| *k > 0. && k.is_finite())
        .collect();
    let curves: Vec<_> = records
        .iter()
        .filter(|r| {
            r.checked()
                && r.is_expression()
                && (show_fits || r.text("origin") == "book_recommendation")
        })
        .collect();
    if points.is_empty() && curves.is_empty() {
        return;
    }
    let mut xs: Vec<f64> = points.iter().map(|(t, _, _)| *t).collect();
    let mut ys: Vec<f64> = points.iter().map(|(_, k, _)| k.log10()).collect();
    let mut lines = vec![];
    for r in curves {
        let (Some(a), Some(b)) = (r.number("temperature_min_K"), r.number("temperature_max_K"))
        else {
            continue;
        };
        let line: Vec<_> = (0..100)
            .filter_map(|i| {
                let t = a + (b - a) * i as f64 / 99.;
                r.evaluate(t).ok().map(|k| (t, k.log10()))
            })
            .collect();
        xs.extend(line.iter().map(|(t, _)| *t));
        ys.extend(line.iter().map(|(_, y)| *y));
        lines.push((line, r.text("origin") == "book_recommendation"));
    }
    if xs.is_empty() || ys.is_empty() {
        return;
    }
    let mut xmin = xs.iter().copied().fold(f64::INFINITY, f64::min);
    let mut xmax = xs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let mut ymin = ys.iter().copied().fold(f64::INFINITY, f64::min);
    let mut ymax = ys.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    if xmax - xmin < 1. {
        xmin -= 5.;
        xmax += 5.;
    }
    if ymax - ymin < 0.1 {
        ymin -= 0.1;
        ymax += 0.1;
    }
    let pad = (ymax - ymin) * 0.12;
    ymin -= pad;
    ymax += pad;
    let (outer, response) =
        ui.allocate_exact_size(Vec2::new(ui.available_width(), 270.), egui::Sense::hover());
    let rect = egui::Rect::from_min_max(
        outer.min + Vec2::new(72., 20.),
        outer.max - Vec2::new(20., 40.),
    );
    let painter = ui.painter();
    painter.rect_filled(outer, 8., Color32::from_rgb(13, 22, 34));
    let xy = |x: f64, y: f64| {
        pos2(
            rect.left() + ((x - xmin) / (xmax - xmin)) as f32 * rect.width(),
            rect.bottom() - ((y - ymin) / (ymax - ymin)) as f32 * rect.height(),
        )
    };
    for i in 0..=4 {
        let x = xmin + (xmax - xmin) * i as f64 / 4.;
        let y = ymin + (ymax - ymin) * i as f64 / 4.;
        let px = xy(x, ymin).x;
        let py = xy(xmin, y).y;
        painter.line_segment(
            [pos2(px, rect.top()), pos2(px, rect.bottom())],
            Stroke::new(1., Color32::from_rgb(34, 48, 65)),
        );
        painter.line_segment(
            [pos2(rect.left(), py), pos2(rect.right(), py)],
            Stroke::new(1., Color32::from_rgb(34, 48, 65)),
        );
        painter.text(
            pos2(px, rect.bottom() + 8.),
            egui::Align2::CENTER_TOP,
            format!("{x:.0}"),
            egui::FontId::proportional(11.),
            MUTED,
        );
        painter.text(
            pos2(rect.left() - 8., py),
            egui::Align2::RIGHT_CENTER,
            format!("{:.1e}", 10_f64.powf(y)),
            egui::FontId::proportional(11.),
            MUTED,
        );
    }
    for (line, recommended) in lines {
        let pts = line.iter().map(|(x, y)| xy(*x, *y)).collect::<Vec<_>>();
        painter.add(egui::Shape::line(
            pts,
            Stroke::new(
                if recommended { 2.3 } else { 1. },
                if recommended {
                    GOLD
                } else {
                    Color32::from_rgb(106, 143, 214)
                },
            ),
        ));
    }
    let mut hovered = None;
    for (t, k, r) in &points {
        let p = xy(*t, k.log10());
        if let Some(u) = r.0["uncertainty"]["absolute"]
            .as_f64()
            .filter(|u| *u > 0. && *u < *k)
        {
            let a = xy(*t, (k - u).log10());
            let b = xy(*t, (k + u).log10());
            painter.line_segment([a, b], Stroke::new(1., Color32::from_rgb(45, 115, 105)));
        }
        painter.circle_filled(p, 3., TEAL);
        if let Some(cursor) = response.hover_pos()
            && cursor.distance(p) < 8.
        {
            hovered = Some(format!(
                "{} · {} K · {:.4e}\n{} · {}",
                r.citation(),
                t,
                k,
                r.pressure_label(),
                r.text("method")
            ));
        }
    }
    painter.text(
        pos2(rect.center().x, outer.bottom() - 4.),
        egui::Align2::CENTER_BOTTOM,
        "Temperature / K",
        egui::FontId::proportional(12.),
        MUTED,
    );
    painter.text(
        pos2(rect.left(), outer.top() + 3.),
        egui::Align2::LEFT_TOP,
        "k / cm³ molecule⁻¹ s⁻¹ · logarithmic scale",
        egui::FontId::proportional(11.),
        MUTED,
    );
    if let Some(text) = hovered {
        response.on_hover_text(text);
    }
    ui.label(RichText::new("● Measured points with reported uncertainty   ━ Recommended / compiled fits   ·   Points retain their individual pressures; hover for details.").small().color(MUTED));
}

impl eframe::App for App {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.frames += 1;
        egui::CentralPanel::default().show(ui,|ui|{
            self.heading(ui);
            if self.db.is_none() {
                ui.heading("Build or select a chemistry database");
                ui.colored_label(GOLD, &self.error);
                ui.label("Run the Python ingestion commands in README.md, then launch with --db /path/to/jeff.sqlite.");
                return;
            }
            egui::ScrollArea::vertical().id_salt(format!("tab-{}",self.tab)).show(ui,|ui|{
                match self.tab {0=>self.reactions_ui(ui),_=>self.properties_ui(ui)}
                ui.add_space(20.);
            });
        });
        if self.screenshot.is_some() {
            if self.frames == 3 {
                ui.ctx()
                    .send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
            }
            let events = ui.ctx().input(|i| i.events.clone());
            for event in events {
                if let egui::Event::Screenshot { image, .. } = event
                    && let Some(path) = self.screenshot.take()
                {
                    let pixels: Vec<u8> = image.pixels.iter().flat_map(|c| c.to_array()).collect();
                    match image::save_buffer(
                        &path,
                        &pixels,
                        image.width() as u32,
                        image.height() as u32,
                        image::ColorType::Rgba8,
                    ) {
                        Ok(()) => eprintln!("Screenshot saved to {}", path.display()),
                        Err(e) => eprintln!("Screenshot failed: {e}"),
                    }
                    ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close);
                }
            }
            if self.frames > 120 {
                eprintln!("Screenshot timed out");
                ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close);
            }
            ui.ctx().request_repaint();
        }
    }
}

fn main() -> eframe::Result {
    let mut args = std::env::args().skip(1);
    let mut db = PathBuf::from("data/processed/jeff.sqlite");
    let mut screenshot = None;
    let mut tab = 0;
    let mut first = String::from("methanol");
    let mut second = String::new();
    let mut reaction_type = String::from("all");
    let mut check = false;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--db" => db = PathBuf::from(args.next().expect("--db requires a path")),
            "--reactant" => first = args.next().expect("--reactant requires a name or formula"),
            "--reaction-type" => {
                reaction_type = args.next().expect("--reaction-type requires a type")
            }
            "--with" => second = args.next().expect("--with requires a name or formula"),
            "--screenshot" => {
                screenshot = Some(PathBuf::from(
                    args.next().expect("--screenshot requires a path"),
                ))
            }
            "--tab" => {
                tab = match args
                    .next()
                    .expect("--tab requires reactions or properties")
                    .as_str()
                {
                    "reactions" => 0,
                    "properties" => 1,
                    other => {
                        eprintln!("Unknown tab: {other}");
                        std::process::exit(2);
                    }
                };
            }
            "--check" => check = true,
            "--help" | "-h" => {
                println!(
                    "Jeff desktop\n  --db PATH\n  --reactant NAME\n  --with NAME\n  --check           verify database lookup without opening a window\n  --screenshot PATH capture this application's window then exit\n  --tab reactions|properties\n  --reaction-type all|bimolecular|unimolecular|termolecular|photochemical|equilibrium"
                );
                return Ok(());
            }
            _ => {
                eprintln!("Unknown argument: {arg}");
                std::process::exit(2);
            }
        }
    }
    if !second.is_empty() {
        first = format!("{first} + {second}");
    }
    if !REACTION_TYPES.iter().any(|(id, _)| *id == reaction_type) {
        eprintln!("Unknown reaction type: {reaction_type}");
        std::process::exit(2);
    }
    if check {
        let app = App::new(db, None, tab, first, reaction_type);
        if !app.error.is_empty() {
            eprintln!("{}", app.error);
            std::process::exit(1);
        }
        println!(
            "Database OK: {} matching reactions; {} selected records.",
            app.reactions.len(),
            app.records.len()
        );
        for rxn in app.reactions {
            println!(
                "{} · {} · {} records",
                rxn.label, rxn.reaction_type, rxn.count
            );
        }
        return Ok(());
    }
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1220., 900.])
            .with_min_inner_size([780., 560.]),
        ..Default::default()
    };
    eframe::run_native(
        "Jeff · Chemical reaction atlas",
        options,
        Box::new(move |cc| {
            let mut fonts = egui::FontDefinitions::default();
            fonts.font_data.insert(
                "DejaVuSans".into(),
                std::sync::Arc::new(egui::FontData::from_static(include_bytes!(
                    "../assets/DejaVuSans.ttf"
                ))),
            );
            fonts
                .families
                .get_mut(&egui::FontFamily::Proportional)
                .unwrap()
                .insert(0, "DejaVuSans".into());
            fonts
                .families
                .get_mut(&egui::FontFamily::Monospace)
                .unwrap()
                .push("DejaVuSans".into());
            cc.egui_ctx.set_fonts(fonts);
            let mut visuals = egui::Visuals::dark();
            visuals.panel_fill = Color32::from_rgb(18, 26, 38);
            visuals.selection.bg_fill = Color32::from_rgb(27, 88, 81);
            visuals.selection.stroke = Stroke::new(1., TEAL);
            visuals.hyperlink_color = TEAL;
            cc.egui_ctx.set_visuals(visuals);
            cc.egui_ctx.set_theme(egui::Theme::Dark);
            let mut style = (*cc.egui_ctx.style_of(egui::Theme::Dark)).clone();
            style.spacing.item_spacing = Vec2::new(10., 7.);
            cc.egui_ctx.set_style_of(egui::Theme::Dark, style);
            Ok(Box::new(App::new(
                db,
                screenshot,
                tab,
                first,
                reaction_type,
            )))
        }),
    )
}

#[cfg(test)]
mod workflow_tests {
    use super::*;

    #[test]
    fn species_search_waits_for_selection_and_new_search_clears_details() {
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("jeff-ui-{}-{stamp}.sqlite", std::process::id()));
        let conn = rusqlite::Connection::open(&path).unwrap();
        conn.execute_batch(include_str!("../src/jeff/schema.sql"))
            .unwrap();
        conn.execute_batch(r#"
            INSERT INTO species VALUES ('methanol','methanol','CH3OH',NULL,NULL,'unverified','{}'),
                ('OH','hydroxyl','OH',NULL,NULL,'unverified','{}'),('Cl','chlorine','Cl',NULL,NULL,'unverified','{}');
            INSERT INTO aliases VALUES ('methanol','methanol','methanol'),('methanol','CH3OH','ch3oh'),('OH','OH','oh'),('Cl','Cl','cl');
            INSERT INTO reactions VALUES ('oh','OH + CH3OH','gas',0,'total','{"reaction_type":"bimolecular"}'),
                ('cl','Cl + CH3OH','gas',0,'total','{"reaction_type":"bimolecular"}'),
                ('photo','CH3OH + hv','gas',0,'photochemical','{"reaction_type":"photochemical"}');
            INSERT INTO participants VALUES ('oh','methanol','reactant',1),('oh','OH','reactant',1),
                ('cl','methanol','reactant',1),('cl','Cl','reactant',1),('photo','methanol','reactant',1);
            INSERT INTO sources VALUES ('fixture','Fixture',2000,NULL,'hash','',1,'{}');
            INSERT INTO pages VALUES (1,'fixture',1,'1',X'00','hash',0,'[]');
            INSERT INTO observations (id,kind,reaction_id,source_id,pdf_page,unit,qualifier,origin,review_status,study_id,data_json)
                VALUES ('point','rate_coefficient','oh','fixture',1,'unit','eq','measurement','transcription_checked','study','{"kind":"rate_coefficient"}'),
                ('yield','product_yield','oh','fixture',1,'1','eq','measurement','transcription_checked','study','{"kind":"product_yield"}'),
                ('phi','quantum_yield','photo','fixture',1,'1','eq','measurement','transcription_checked','study','{"kind":"quantum_yield"}');
        "#).unwrap();
        drop(conn);
        let mut app = App::new(path.clone(), None, 0, "methanol".into(), "all".into());
        assert!(app.error.is_empty(), "{}", app.error);
        assert_eq!(app.reactions.len(), 3);
        assert_eq!(app.selected, None);
        assert!(app.records.is_empty());
        app.selected = app.reactions.iter().position(|r| r.id == "oh");
        app.select_reaction();
        assert_eq!(app.records.len(), 2);
        app.query = "OH+CH₃OH".into();
        app.search();
        assert_eq!(app.selected, Some(0));
        assert_eq!(app.records.len(), 2);
        app.query = "methanol".into();
        app.reaction_type = "photochemical".into();
        app.search();
        assert_eq!(app.reactions.len(), 1);
        assert_eq!(app.selected, None);
        assert!(app.records.is_empty());
        app.query = "methanol + hν".into();
        app.search();
        assert_eq!(app.selected, Some(0));
        assert_eq!(app.records[0].text("kind"), "quantum_yield");
        app.reaction_type = "bimolecular".into();
        app.search();
        assert!(!app.error.is_empty());
        assert!(app.records.is_empty());
        app.query = "missing + OH".into();
        app.search();
        assert!(app.error.is_empty());
        assert!(app.reactions.is_empty());
        assert_eq!(app.selected, None);
        assert!(app.records.is_empty());
        drop(app);
        std::fs::remove_file(path).unwrap();
    }
}
