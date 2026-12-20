"""Descriptor-level checks: sections 4, 5 (definitions), 6 and the version rules of 8."""

from __future__ import annotations

import pytest

from .conftest import codes, issue


def test_missing_descriptor(bundle):
    bundle.descriptor_path.unlink()
    report = bundle.validate()
    assert codes(report) == {"descriptor-invalid"}


def test_descriptor_not_json(bundle):
    bundle.descriptor_path.write_text("{not json", encoding="utf-8")
    assert codes(bundle.validate()) == {"descriptor-invalid"}


def test_descriptor_breaks_data_package_profile(bundle):
    bundle.edit(lambda d: d.__setitem__("licenses", "MIT"))
    report = bundle.validate()
    assert "descriptor-invalid" in codes(report)
    assert "licenses" in issue(report, "descriptor-invalid").message


@pytest.mark.parametrize("version", [None, "2.0", "v2.0.0", "02.0.0", 2])
def test_spec_version_malformed(bundle, version):
    def fn(d):
        if version is None:
            del d["snapshot"]["spec_version"]
        else:
            d["snapshot"]["spec_version"] = version

    bundle.edit(fn)
    assert codes(bundle.validate()) == {"spec-version-unsupported"}


@pytest.mark.parametrize("version", ["1.0.0", "3.0.0"])
def test_spec_version_other_major(bundle, version):
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", version))
    report = bundle.validate()
    assert codes(report) == {"spec-version-unsupported"}
    assert not report.valid


def test_spec_version_newer_minor_is_lenient(bundle):
    def fn(d):
        d["snapshot"]["spec_version"] = "2.3.0"
        d["snapshot"]["future_property"] = {"anything": True}

    bundle.edit(fn)
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"spec-version-newer-minor"}


def test_newer_patch_is_fine(bundle):
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", "2.0.7"))
    assert codes(bundle.validate()) == set()


def test_no_snapshot_object(bundle):
    bundle.edit(lambda d: d.pop("snapshot"))
    assert codes(bundle.validate()) == {"spec-version-unsupported"}


@pytest.mark.parametrize(
    "key, value",
    [
        ("$schema", "https://datapackage.org/profiles/1.0/datapackage.json"),
        ("name", "Swiss Dailies"),
        ("created", "2026-10-29T10:11:00+01:00"),
        ("created", "2026-10-29T10:11:00.5Z"),
        ("created", "2026-13-29T10:11:00Z"),
    ],
)
def test_package_properties(bundle, key, value):
    bundle.edit(lambda d: d.__setitem__(key, value))
    report = bundle.validate()
    assert "descriptor-property-invalid" in codes(report)
    assert key in issue(report, "descriptor-property-invalid").message


@pytest.mark.parametrize(
    "producer", [None, {"name": "x"}, {"name": "", "version": "1"}, "snapshot-builder 0.4.2"]
)
def test_producer(bundle, producer):
    def fn(d):
        if producer is None:
            del d["snapshot"]["producer"]
        else:
            d["snapshot"]["producer"] = producer

    bundle.edit(fn)
    assert codes(bundle.validate()) == {"descriptor-property-invalid"}


def _without_articulation(bundle):
    """The example's articulation needs its topic_anchor attribute; tests that replace the attributes drop it."""
    bundle.drop_column("inferred_statements", "articulation")
    bundle.drop_column("inferred_claims", "articulation")


@pytest.mark.parametrize(
    "attributes",
    [
        [{"name": "Country", "value": "CH", "description": "Country.", "sharing": "public"}],
        [{"name": "country", "value": "CH", "sharing": "public"}],
        [{"name": "country", "value": "CH", "description": "", "sharing": "public"}],
        [{"name": "country", "value": "CH", "description": "a", "sharing": "public"},
         {"name": "country", "value": "FR", "description": "b", "sharing": "public"}],
        {"country": "CH"},
    ],
)
def test_corpus_attributes(bundle, attributes):
    _without_articulation(bundle)
    bundle.edit(lambda d: d["snapshot"].__setitem__("corpus_attributes", attributes))
    assert codes(bundle.validate()) == {"descriptor-property-invalid"}


def test_corpus_attribute_value_may_be_null(bundle):
    _without_articulation(bundle)
    attrs = [{"name": "country", "value": None, "description": "Unknown.", "sharing": "public"}]
    bundle.edit(lambda d: d["snapshot"].__setitem__("corpus_attributes", attrs))
    assert codes(bundle.validate()) == set()


def test_unknown_snapshot_property(bundle):
    bundle.edit(lambda d: d["snapshot"].__setitem__("pipeline_run", "42"))
    report = bundle.validate()
    assert codes(report) == {"descriptor-property-invalid"}
    assert "pipeline_run" in issue(report, "descriptor-property-invalid").message


def test_recommended_properties(bundle):
    def fn(d):
        del d["title"]
        del d["snapshot"]["claim_inference"]
        d["snapshot"]["statement_inference"]["description"] = " "

    bundle.edit(fn)
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"recommended-property-missing"}
    assert len(report.warnings) == 3


def test_inference_description_must_be_a_string(bundle):
    bundle.edit(lambda d: d["snapshot"]["claim_inference"].__setitem__("description", 7))
    assert codes(bundle.validate()) == {"descriptor-property-invalid"}


# --- resources


def test_resource_not_declared(bundle):
    bundle.edit(lambda d: d.__setitem__("resources", [r for r in d["resources"] if r["name"] != "inferred_actors"]))
    report = bundle.validate()
    # Its file, no longer a data table, is a file with no sharing label.
    assert codes(report) == {"resource-missing", "sharing-undeclared"}
    assert issue(report, "resource-missing").resource == "inferred_actors"


def test_resource_with_another_path(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors").__setitem__("path", "data/actors.csv"))
    assert codes(bundle.validate()) == {"resource-missing"}


def test_resource_file_absent(bundle):
    bundle.csv_path("inferred_actors").unlink()
    assert codes(bundle.validate()) == {"resource-missing"}


def test_old_resource_names_are_not_standard(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_claims").__setitem__("name", "claims"))
    report = bundle.validate()
    assert "resource-missing" in codes(report)
    assert "resource-definition-invalid" in codes(report)  # an extra resource "claims" at the wrong path


@pytest.mark.parametrize(
    "key, value",
    [
        ("dialect", {"delimiter": ","}),
        ("encoding", "latin-1"),
        ("format", "tsv"),
        ("mediatype", "text/plain"),
        ("type", "json"),
        ("schema", "schemas/actors.json"),
    ],
)
def test_resource_properties(bundle, key, value):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors").__setitem__(key, value))
    assert "resource-definition-invalid" in codes(bundle.validate())


def test_resource_property_missing(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors").pop("mediatype"))
    assert codes(bundle.validate()) == {"resource-definition-invalid"}


@pytest.mark.parametrize("option, value", [("missingValues", ["", "NA"]), ("fieldsMatch", "subset")])
def test_schema_representation_options(bundle, option, value):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors")["schema"].__setitem__(option, value))
    assert codes(bundle.validate()) == {"resource-definition-invalid"}


def test_fields_match_cannot_hide_a_reordered_header(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors")["schema"].__setitem__("fieldsMatch", "equal"))
    rows = bundle.rows("inferred_actors")
    bundle.write_rows("inferred_actors", [[r[1], r[0], r[2]] for r in rows])
    assert {"resource-definition-invalid", "header-mismatch"} <= codes(bundle.validate())


def test_missing_values_cannot_turn_na_into_null(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors")["schema"].__setitem__("missingValues", ["", "NA"]))
    bundle.set_cell("inferred_actors", "actor-1", "canonical_name", "NA")
    assert codes(bundle.validate()) == {"resource-definition-invalid"}  # "NA" is a valid name


# --- keys


def test_primary_key_not_declared_still_checked(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_statements")["schema"].pop("primaryKey"))
    bundle.set_cell("inferred_statements", "st-2", "id", "st-1")
    assert {"key-definition-mismatch", "duplicate-id"} <= codes(bundle.validate())


def test_foreign_key_not_declared_still_checked(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_statements")["schema"].pop("foreignKeys"))
    bundle.set_cell("inferred_statements", "st-1", "claim_id", "claim-99")
    report = bundle.validate()
    assert {"key-definition-mismatch", "dangling-reference"} <= codes(report)
    assert len([i for i in report.errors if i.code == "key-definition-mismatch"]) == 2


def test_foreign_key_on_standard_field(bundle):
    def fn(d):
        fks = bundle.resource(d, "inferred_claims")["schema"]["foreignKeys"]
        fks.append({"fields": ["text"], "reference": {"resource": "inferred_statements", "fields": ["text"]}})

    bundle.edit(fn)
    assert "key-definition-mismatch" in codes(bundle.validate())


def test_primary_key_as_string_is_accepted(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors")["schema"].__setitem__("primaryKey", "id"))
    assert codes(bundle.validate()) == set()


# --- fields


def test_required_field_missing(bundle):
    bundle.drop_column("inferred_actors", "canonical_name")
    report = bundle.validate()
    assert codes(report) == {"field-missing"}
    assert issue(report, "field-missing").field == "canonical_name"


def test_conventional_fields_may_be_dropped(bundle):
    for name in ("title", "url", "outlet", "language", "main_point"):
        bundle.drop_column("source_documents", name)
    bundle.drop_column("inferred_actors", "kind")
    bundle.drop_column("inferred_claims", "text_short")
    bundle.drop_column("inferred_statements", "raw_actor_aliases")
    bundle.drop_column("inferred_claims", "start_date")
    bundle.drop_column("inferred_claims", "end_date")
    assert codes(bundle.validate()) == set()


def test_claim_dates_declared_together(bundle):
    bundle.drop_column("inferred_claims", "end_date")
    report = bundle.validate()
    assert codes(report) == {"field-missing"}
    assert issue(report, "field-missing").field == "end_date"


@pytest.mark.parametrize(
    "resource, name, change",
    [
        ("inferred_statements", "char_start", {"type": "number"}),
        ("inferred_statements", "char_end", {"constraints": {"required": True}}),
        ("inferred_statements", "char_start", {"constraints": {"required": True, "minimum": -1}}),
        ("inferred_statements", "text", {"constraints": {}}),
        ("inferred_statements", "inferred_at", {"format": "%Y-%m-%d %H:%M:%S"}),
        ("source_documents", "url", {"format": "default"}),
        ("source_documents", "published_at", {"type": "string"}),
        ("inferred_actors", "kind", {"constraints": {"enum": ["person"]}}),
    ],
)
def test_standard_field_definition(bundle, resource, name, change):
    bundle.edit_field(resource, name, lambda f: f.update(change))
    report = bundle.validate()
    assert "field-definition-mismatch" in codes(report)
    assert issue(report, "field-definition-mismatch").field == name


def test_standard_field_may_add_constraints(bundle):
    bundle.edit_field("source_documents", "title", lambda f: f.update({"constraints": {"required": True}}))
    bundle.edit_field("source_documents", "type", lambda f: f["constraints"].update({"enum": ["article"]}))
    assert codes(bundle.validate()) == set()


def test_added_constraint_is_enforced(bundle):
    bundle.edit_field("source_documents", "title", lambda f: f.update({"constraints": {"required": True}}))
    bundle.set_cell("source_documents", "doc-002", "title", "")
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_published_at_as_datetime(bundle):
    bundle.edit_field("source_documents", "published_at", lambda f: f.update({"type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ"}))
    bundle.set_cell("source_documents", "doc-001", "published_at", "2026-10-26T07:00:00Z")
    bundle.set_cell("source_documents", "doc-002", "published_at", "2026-10-28T16:00:00Z")
    assert codes(bundle.validate()) == set()


@pytest.mark.parametrize(
    "change",
    [
        {"trueValues": ["true", "yes"]},
        {"falseValues": ["false"]},
        {"missingValues": [""]},
    ],
)
def test_field_representation_options(bundle, change):
    bundle.edit_field("source_documents", "paywalled", lambda f: f.update(change))
    assert codes(bundle.validate()) == {"field-definition-invalid"}


def test_flex_datetime_needs_the_timestamp_format(bundle):
    bundle.add_column(
        "source_documents",
        {"name": "collected_at", "type": "datetime", "description": "When the document was collected."},
        "2026-10-27T05:00:00Z",
    )
    assert codes(bundle.validate()) == {"field-definition-invalid"}


def test_flex_field_without_type(bundle):
    bundle.add_column("source_documents", {"name": "section", "description": "Newspaper section."}, "local")
    assert codes(bundle.validate()) == {"field-definition-invalid"}


def test_flex_field_with_unknown_type(bundle):
    bundle.add_column("source_documents", {"name": "section", "type": "text", "description": "Newspaper section."}, "local")
    assert "field-definition-invalid" in codes(bundle.validate())


def test_field_undocumented(bundle):
    bundle.edit_field("inferred_actors", "canonical_name", lambda f: f.pop("description"))
    bundle.add_column("inferred_actors", {"name": "wikidata_id", "type": "string", "description": "  "})
    report = bundle.validate()
    assert codes(report) == {"field-undocumented"}
    assert len(report.errors) == 2


def test_flex_name_style(bundle):
    bundle.add_column("inferred_statements", {"name": "Sentiment", "type": "number", "description": "Sentiment score."}, "0.5")
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"flex-name-style"}


# --- extra resources


def _add_outlets(bundle, path="data/outlets.csv"):
    def fn(d):
        d["resources"].append(
            {
                "name": "outlets",
                "description": "One row per outlet.",
                "sharing": "public",
                "type": "table",
                "path": path,
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": {
                    "fields": [
                        {"name": "id", "type": "string", "constraints": {"required": True}, "description": "Outlet id."},
                        {"name": "name", "type": "string", "description": "Outlet name."},
                        {"name": "founded", "type": "date", "description": "Founding date."},
                    ],
                    "primaryKey": ["id"],
                },
            }
        )
        docs = bundle.resource(d, "source_documents")["schema"]
        docs["fields"].append({"name": "outlet_id", "type": "string", "description": "Flex: outlet of the document.", "sharing": "public"})
        docs.setdefault("foreignKeys", []).append({"fields": ["outlet_id"], "reference": {"resource": "outlets", "fields": ["id"]}})

    bundle.edit(fn)
    (bundle.root / "data" / "outlets.csv").write_text("id,name,founded\nqlm,Le Quotidien Lémanique,1998-03-01\n", encoding="utf-8")
    rows = bundle.rows("source_documents")
    rows[0].append("outlet_id")
    rows[1].append("qlm")
    rows[2].append("")
    bundle.write_rows("source_documents", rows)


def test_extra_resource_with_foreign_key(bundle):
    _add_outlets(bundle)
    report = bundle.validate()
    assert codes(report) == set()
    assert report.stats["rows"]["outlets"] == 1


def test_extra_resource_foreign_key_is_checked(bundle):
    _add_outlets(bundle)
    bundle.set_cell("source_documents", "doc-001", "outlet_id", "nope")
    report = bundle.validate()
    assert codes(report) == {"dangling-reference"}
    assert issue(report, "dangling-reference").row_ids == ["doc-001"]


def test_extra_resource_cells_follow_section_3_3(bundle):
    _add_outlets(bundle)
    (bundle.root / "data" / "outlets.csv").write_text("id,name,founded\nqlm,Le Quotidien Lémanique,1998-3-1\n", encoding="utf-8")
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_extra_resource_at_another_path(bundle):
    _add_outlets(bundle, path="extra/outlets.csv")
    assert "resource-definition-invalid" in codes(bundle.validate())


def test_foreign_key_to_undeclared_resource(bundle):
    def fn(d):
        docs = bundle.resource(d, "source_documents")["schema"]
        docs["fields"].append({"name": "outlet_id", "type": "string", "description": "Flex: outlet.", "sharing": "public"})
        docs["foreignKeys"] = [{"fields": ["outlet_id"], "reference": {"resource": "outlets", "fields": ["id"]}}]

    bundle.edit(fn)
    rows = bundle.rows("source_documents")
    bundle.write_rows("source_documents", [r + [v] for r, v in zip(rows, ["outlet_id", "x", "y"])])
    assert codes(bundle.validate()) == {"resource-definition-invalid"}


def test_duplicate_resource_name(bundle):
    bundle.edit(lambda d: d["resources"].append(dict(bundle.resource(d, "inferred_actors"))))
    assert "resource-definition-invalid" in codes(bundle.validate())


def test_text_short_on_statements_is_a_flex_field(bundle):
    # 2.0.0 moved the short version to claims: on statements, the name is no longer standard.
    bundle.add_column("inferred_statements", {"name": "text_short", "type": "string", "description": "A shorter version."}, "Short.")
    assert codes(bundle.validate()) == set()


def test_text_short_on_claims_is_standard(bundle):
    bundle.edit_field("inferred_claims", "text_short", lambda f: f.__setitem__("type", "integer"))
    assert "field-definition-mismatch" in codes(bundle.validate())


# --- author, its provenance and licence (2.1, section 5.1)


@pytest.mark.parametrize("name", ["author", "author_source", "license"])
def test_author_fields_are_standard_in_2_1(bundle, name):
    bundle.edit_field("source_documents", name, lambda f: f.__setitem__("type", "integer"))
    assert codes(bundle.validate()) == {"field-definition-mismatch"}


@pytest.mark.parametrize("name", ["author", "author_source", "license"])
def test_author_fields_are_flex_fields_in_2_0(bundle, name):
    # In a 2.0 bundle the names aren't standard: the producer's own meaning holds (section 6.2).
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", "2.0.0"))
    bundle.edit_field("source_documents", name, lambda f: f.__setitem__("type", "integer"))
    for row_id in ("doc-001", "doc-002"):
        bundle.set_cell("source_documents", row_id, name, "1")
    assert codes(bundle.validate()) == set()


def test_author_source_is_an_open_list(bundle):
    bundle.set_cell("source_documents", "doc-001", "author_source", "publisher_feed")
    assert codes(bundle.validate()) == set()


# --- defined fields and the topic anchor (sections 5 and 6.3)


def _drop_anchor(d):
    d["snapshot"]["corpus_attributes"] = [a for a in d["snapshot"]["corpus_attributes"] if a["name"] != "topic_anchor"]


def test_articulation_without_anchor(bundle):
    bundle.edit(_drop_anchor)
    report = bundle.validate()
    assert codes(report) == {"articulation-without-anchor"}
    assert "inferred_statements and inferred_claims" in issue(report, "articulation-without-anchor").message


@pytest.mark.parametrize("value", ["", None, ["farming"]])
def test_anchor_must_be_a_non_empty_string(bundle, value):
    bundle.edit(lambda d: next(a for a in d["snapshot"]["corpus_attributes"] if a["name"] == "topic_anchor").__setitem__("value", value))
    assert codes(bundle.validate()) == {"articulation-without-anchor"}


def test_no_articulation_needs_no_anchor(bundle):
    bundle.edit(_drop_anchor)
    bundle.drop_column("inferred_statements", "articulation")
    bundle.drop_column("inferred_claims", "articulation")
    assert codes(bundle.validate()) == set()


@pytest.mark.parametrize(
    "resource, row_id, field, value",
    [
        ("source_documents", "doc-001", "translation_status", "machine"),
        ("source_documents", "doc-001", "inference_status", "done"),
        ("inferred_statements", "st-1", "articulation", "connected"),  # a claim's value, not a statement's
        ("inferred_claims", "claim-1", "articulation", "text"),  # a statement's value, not a claim's
    ],
)
def test_defined_fields_keep_their_values(bundle, resource, row_id, field, value):
    bundle.set_cell(resource, row_id, field, value)
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_a_translated_document(bundle):
    bundle.set_cell("source_documents", "doc-002", "translation_status", "translated")
    bundle.set_cell("source_documents", "doc-002", "original_language", "de")
    bundle.set_cell("source_documents", "doc-002", "original_title", "Streit um die Tarife")
    assert codes(bundle.validate()) == set()


# --- descriptions (2.1, section 4.3)


def test_every_resource_has_a_description(bundle):
    for name in ("inferred_actors", "claim_map"):
        bundle.edit(lambda d, name=name: bundle.resource(d, name).pop("description"))
    bundle.edit(lambda d: bundle.resource(d, "inferred_claims").__setitem__("description", " "))
    report = bundle.validate()
    assert report.valid and codes(report) == {"recommended-property-missing"}
    assert {i.resource for i in report.warnings} == {"inferred_actors", "claim_map", "inferred_claims"}


def test_resource_descriptions_are_not_asked_of_a_2_0_bundle(bundle):
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", "2.0.0"))
    bundle.edit(lambda d: [r.pop("description") for r in d["resources"]])
    assert codes(bundle.validate()) == set()


def test_a_file_entry_may_carry_a_description(bundle):
    bundle.edit(lambda d: d["snapshot"]["files"].append(
        {"path": "reports/statements/", "sharing": "restricted", "description": "Statement inference's pages."}))
    assert codes(bundle.validate(strict=True)) == set()
