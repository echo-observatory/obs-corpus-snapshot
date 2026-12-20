"""CSV files, cells and rows: sections 3, 5 (data) and 7."""

from __future__ import annotations

import json

import pytest

from .conftest import codes, issue


# --- bytes


def test_byte_order_mark(bundle):
    path = bundle.csv_path("inferred_actors")
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    report = bundle.validate()
    assert codes(report) == {"csv-format-invalid"}
    assert "byte order mark" in issue(report, "csv-format-invalid").message


def test_crlf_records(bundle):
    path = bundle.csv_path("inferred_actors")
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    report = bundle.validate()
    assert codes(report) == {"csv-format-invalid"}
    found = issue(report, "csv-format-invalid")
    assert found.count == 4 and found.row_numbers == [1, 2, 3, 4]


def test_crlf_inside_quoted_text_is_not_a_record_terminator(bundle):
    rows = bundle.rows("source_documents")
    rows[2][1] = rows[2][1].replace(". Die", ".\r\nDie")
    bundle.write_rows("source_documents", rows)
    report = bundle.validate()
    # Only a warning on the text itself (and on the statements whose offsets now drift).
    assert codes(report) == {"text-not-normalised", "source-text-changed"}


def test_last_record_without_newline(bundle):
    path = bundle.csv_path("inferred_actors")
    path.write_bytes(path.read_bytes().rstrip(b"\n"))
    assert codes(bundle.validate()) == {"csv-format-invalid"}


def test_not_utf8(bundle):
    path = bundle.csv_path("source_documents")
    path.write_bytes(path.read_text(encoding="utf-8").encode("latin-1"))
    report = bundle.validate()
    assert "csv-format-invalid" in codes(report)
    assert "UTF-8" in issue(report, "csv-format-invalid").message


def test_empty_file(bundle):
    bundle.csv_path("inferred_actors").write_bytes(b"")
    report = bundle.validate()
    assert codes(report) == {"csv-format-invalid"}


def test_semicolon_file(bundle):
    # frictionless sniffs the delimiter when no dialect is declared; the validator must not.
    path = bundle.csv_path("inferred_actors")
    path.write_text(path.read_text(encoding="utf-8").replace(",", ";"), encoding="utf-8")
    assert codes(bundle.validate()) == {"header-mismatch"}


# --- header and rows


def test_reordered_header(bundle):
    rows = bundle.rows("inferred_actors")
    bundle.write_rows("inferred_actors", [[r[1], r[0], r[2]] for r in rows])
    report = bundle.validate()
    # Row-level noise from the misaligned columns is not reported.
    assert codes(report) == {"header-mismatch"}


def test_extra_and_missing_cells(bundle):
    rows = bundle.rows("inferred_actors")
    rows[1].append("surplus")
    rows[2].pop()
    bundle.write_rows("inferred_actors", rows)
    report = bundle.validate()
    assert codes(report) == {"row-invalid"}
    assert len(report.errors) == 2


def test_blank_row(bundle):
    path = bundle.csv_path("inferred_actors")
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert codes(bundle.validate()) == {"row-invalid"}


def test_missing_required_cell_is_one_problem(bundle):
    rows = bundle.rows("inferred_actors")
    rows[1] = rows[1][:1]
    bundle.write_rows("inferred_actors", rows)
    assert codes(bundle.validate()) == {"row-invalid"}


# --- cells


def test_null_in_required_field(bundle):
    bundle.set_cell("inferred_statements", "st-2", "text", "")
    report = bundle.validate()
    assert codes(report) == {"cell-invalid"}
    found = issue(report, "cell-invalid")
    assert (found.resource, found.field, found.row_ids) == ("inferred_statements", "text", ["st-2"])
    assert found.row_numbers == [3]
    assert "null" in found.message


@pytest.mark.parametrize(
    "value",
    ["2026-10-29T10:11:00+01:00", "2026-10-29T10:11:00", "2026-10-29T10:11:00.5Z", "2026-1-9T1:2:3Z", "2026-10- 9T10:11:00Z"],
)
def test_timestamp_form(bundle, value):
    bundle.set_cell("inferred_statements", "st-1", "inferred_at", value)
    report = bundle.validate()
    assert codes(report) == {"cell-invalid"}
    assert len(report.errors) == 1


@pytest.mark.parametrize("value", ["2026-1-7", "2026-01-07T00:00:00Z", "07/01/2026"])
def test_date_form(bundle, value):
    bundle.set_cell("inferred_claims", "claim-2", "start_date", value)
    assert "cell-invalid" in codes(bundle.validate())


@pytest.mark.parametrize("value", ["True", "TRUE", "1", "yes"])
def test_boolean_form(bundle, value):
    bundle.set_cell("source_documents", "doc-001", "paywalled", value)
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_kind_outside_its_list(bundle):
    bundle.set_cell("inferred_actors", "actor-3", "kind", "group")
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_kind_may_be_null(bundle):
    bundle.set_cell("inferred_actors", "actor-3", "kind", "")
    assert codes(bundle.validate()) == set()


def test_negative_offset(bundle):
    bundle.set_cell("inferred_statements", "st-1", "char_start", "-1")
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_url_must_be_a_uri(bundle):
    bundle.set_cell("source_documents", "doc-001", "url", "not a url")
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_many_bad_cells_are_one_issue(bundle):
    rows = bundle.rows("inferred_statements")
    col = rows[0].index("inferred_at")
    for i in range(30):
        new = list(rows[1])
        new[0] = f"st-x{i}"
        new[col] = "2026-1-1T00:00:00Z"
        rows.append(new)
    bundle.write_rows("inferred_statements", rows)
    report = bundle.validate()
    assert codes(report) == {"cell-invalid"}
    found = issue(report, "cell-invalid")
    assert found.count == 30
    assert len(found.row_ids) == 20 and found.row_ids[0] == "st-x0"


# --- keys


def test_duplicate_id(bundle):
    bundle.set_cell("inferred_actors", "actor-2", "id", "actor-1")
    report = bundle.validate()
    assert "duplicate-id" in codes(report)


def test_dangling_references(bundle):
    bundle.set_cell("inferred_statements", "st-5", "source_document_id", "doc-999")
    bundle.set_cell("inferred_claims", "claim-4", "actor_id", "actor-999")
    report = bundle.validate()
    assert "dangling-reference" in codes(report)
    assert {i.resource for i in report.errors if i.code == "dangling-reference"} == {"inferred_statements", "inferred_claims"}


def test_null_claim_id_is_not_dangling(bundle):
    bundle.set_cell("inferred_statements", "st-2", "claim_id", "")
    bundle.edit(lambda d: None)
    report = bundle.validate()
    assert "dangling-reference" not in codes(report)


# --- custom checks


def test_claim_without_statements(bundle):
    bundle.append_row(
        "inferred_claims",
        {"id": "claim-5", "actor_id": "actor-1", "text": "Unbacked.", "inferred_at": "2026-10-29T09:45:00Z",
         "inference_tool": "example-claimer", "inference_version": "0.3.1"},
    )
    report = bundle.validate()
    assert codes(report) == {"claim-without-statements", "claim-map-incomplete"}    # nor is it on the map
    assert issue(report, "claim-without-statements").row_ids == ["claim-5"]


def test_claim_dates_reversed(bundle):
    bundle.set_cell("inferred_claims", "claim-1", "start_date", "2026-10-30")
    assert codes(bundle.validate()) == {"claim-dates-invalid"}


def test_claim_with_one_date_only(bundle):
    bundle.set_cell("inferred_claims", "claim-1", "end_date", "")
    assert codes(bundle.validate()) == set()


@pytest.mark.parametrize(
    "start, end, length",
    [("10", "10", "280"), ("20", "10", "280"), ("0", "281", "280")],
)
def test_offsets_out_of_range(bundle, start, end, length):
    bundle.set_cell("inferred_statements", "st-1", "char_start", start)
    bundle.set_cell("inferred_statements", "st-1", "char_end", end)
    bundle.set_cell("inferred_statements", "st-1", "source_text_length", length)
    assert "offsets-out-of-range" in codes(bundle.validate())


def test_char_end_zero_is_reported_once(bundle):
    bundle.set_cell("inferred_statements", "st-1", "char_start", "0")
    bundle.set_cell("inferred_statements", "st-1", "char_end", "0")
    assert codes(bundle.validate()) == {"cell-invalid"}


@pytest.mark.parametrize("value", ["[]", "[1]", '[""]', '["Claire Dubois", null]'])
def test_aliases_invalid(bundle, value):
    bundle.set_cell("inferred_statements", "st-1", "raw_actor_aliases", value)
    assert codes(bundle.validate()) == {"aliases-invalid"}


@pytest.mark.parametrize("value", ['["Claire', '"Claire Dubois"', '{"name": "x"}'])
def test_aliases_not_an_array_is_a_cell_error(bundle, value):
    bundle.set_cell("inferred_statements", "st-1", "raw_actor_aliases", value)
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_hash_mismatch_is_table_invalid(bundle):
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors").__setitem__("hash", "sha256:" + "0" * 64))
    assert codes(bundle.validate()) == {"table-invalid"}


# --- warnings


def _statement(**cells):
    row = {"id": "st-6", "source_document_id": "doc-002", "text": "Unattributed.", "inferred_at": "2026-10-29T09:30:00Z",
           "inference_tool": "karaage", "inference_version": "1.2.0", "source_text_length": "231",
           "char_start": "0", "char_end": "10", "claim_status": "set-aside"}
    return row | cells


def test_statement_set_aside(bundle):
    bundle.append_row("inferred_statements", _statement())
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"statement-set-aside"}
    assert report.stats["set_aside_statements"] == 1
    assert report.stats["claim_rejected_statements"] == 0


def test_statement_claim_rejected(bundle):
    bundle.append_row("inferred_statements", _statement(claim_status="claim-rejected"))
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"statement-claim-rejected"}  # apart from set-aside statements
    assert report.stats["claim_rejected_statements"] == 1
    assert report.stats["set_aside_statements"] == 0


@pytest.mark.parametrize(
    "cells",
    [
        {"claim_status": "claimed"},  # claimed, with no claim
        {"claim_status": "set-aside", "claim_id": "claim-4"},
        {"claim_status": "claim-rejected", "claim_id": "claim-4"},
    ],
)
def test_claim_status_invalid(bundle, cells):
    bundle.append_row("inferred_statements", _statement(**cells))
    report = bundle.validate()
    assert codes(report) == {"claim-status-invalid"}
    assert issue(report, "claim-status-invalid").row_ids == ["st-6"]


@pytest.mark.parametrize("value", ["", "rejected"])
def test_claim_status_value(bundle, value):
    bundle.set_cell("inferred_statements", "st-1", "claim_status", value)
    assert codes(bundle.validate()) == {"cell-invalid"}


def test_claim_status_is_required(bundle):
    bundle.drop_column("inferred_statements", "claim_status")
    assert "field-missing" in codes(bundle.validate())


def test_actor_without_claims(bundle):
    bundle.append_row("inferred_actors", {"id": "actor-4", "canonical_name": "Nobody"})
    report = bundle.validate()
    assert report.valid and codes(report) == {"actor-without-claims"}


def test_source_text_changed(bundle):
    bundle.set_cell("source_documents", "doc-002", "text", "Zürich. Shortened text.")
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"source-text-changed"}
    assert issue(report, "source-text-changed").count == 2
    assert report.stats["documents_with_changed_text"] == 1


def test_published_at_null_or_absent(bundle):
    bundle.set_cell("source_documents", "doc-002", "published_at", "")
    report = bundle.validate()
    assert report.valid and codes(report) == {"published-at-missing"}
    bundle.drop_column("source_documents", "published_at")
    assert codes(bundle.validate()) == {"published-at-missing"}


def test_duplicate_origin(bundle):
    bundle.set_cell("source_documents", "doc-002", "origin_id", "a-1001")
    report = bundle.validate()
    assert report.valid and codes(report) == {"duplicate-origin"}
    assert issue(report, "duplicate-origin").row_ids == ["doc-002"]


def test_duplicate_actor_name(bundle):
    bundle.set_cell("inferred_actors", "actor-3", "canonical_name", "Claire Dubois")
    report = bundle.validate()
    assert report.valid and codes(report) == {"duplicate-actor-name"}


def test_text_not_nfc(bundle):
    rows = bundle.rows("source_documents")
    rows[1][1] = rows[1][1].replace("é", "é")  # decomposed é, same meaning, more code points
    bundle.write_rows("source_documents", rows)
    assert "text-not-normalised" in codes(bundle.validate())


def test_large_text_field(bundle):
    rows = bundle.rows("source_documents")
    rows[2][1] = rows[2][1] + " " + "x" * 300_000
    bundle.write_rows("source_documents", rows)
    report = bundle.validate()
    assert codes(report) == {"source-text-changed"}


# --- strict mode


def test_strict_and_allow(bundle):
    bundle.append_row("inferred_actors", {"id": "actor-4", "canonical_name": "Nobody"})
    assert bundle.validate().valid
    strict = bundle.validate(strict=True)
    assert not strict.valid and strict.errors[0].code == "actor-without-claims"
    allowed = bundle.validate(strict=True, allow=["actor-without-claims"])
    assert allowed.valid and codes(allowed) == {"actor-without-claims"}


def test_report_to_dict_is_json(bundle):
    bundle.set_cell("inferred_actors", "actor-3", "kind", "group")
    data = json.loads(bundle.validate().to_json())
    assert data["valid"] is False
    assert data["errors"][0]["code"] == "cell-invalid"
    assert data["errors"][0]["row_ids"] == ["actor-3"]
