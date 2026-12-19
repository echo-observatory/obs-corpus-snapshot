"""Reports: snapshot.reports, reports/index.html and link templates (section 4.4)."""

from __future__ import annotations

import pytest

from .conftest import codes, issue

STATEMENTS_REPORT = "reports/statements/index.html"


def set_reports(bundle, reports):
    bundle.edit(lambda d: d["snapshot"].__setitem__("reports", reports))


def entry(**changes):
    base = {"path": STATEMENTS_REPORT, "step": "Infer statements", "mediatype": "text/html",
            "description": "Statement inference.", "links": {"source_documents": "reports/statements/{id}.html"}}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def test_no_reports_is_valid(bundle):
    bundle.edit(lambda d: d["snapshot"].pop("reports"))
    assert codes(bundle.validate()) == set()


def test_links_are_optional(bundle):
    set_reports(bundle, [entry(links=None)])
    assert codes(bundle.validate()) == set()


def test_several_reports_may_link_one_resource(bundle):
    (bundle.root / "reports" / "filter").mkdir()
    (bundle.root / "reports" / "filter" / "index.html").write_text("<p id='doc-001'></p><p id='doc-002'></p>", encoding="utf-8")
    set_reports(bundle, [entry(), entry(path="reports/filter/index.html", step="Filter",
                                        links={"source_documents": "reports/filter/index.html#{id}"})])
    assert codes(bundle.validate()) == set()


@pytest.mark.parametrize(
    "reports",
    [
        {"path": STATEMENTS_REPORT},
        ["reports/statements/index.html"],
        [entry(step="")],
        [entry(description=None)],
        [entry(mediatype=None)],
        [entry(path="reports/statements/absent.html")],
        [entry(path="monitoring/doc-001.html")],
        [entry(path="reports/../datapackage.json")],
        [entry(path="reports//statements/index.html")],
        [entry(path="reports\\statements\\index.html")],
        [entry(links=["reports/statements/{id}.html"])],
        [entry(links={"source_documents": 3})],
    ],
)
def test_report_invalid(bundle, reports):
    set_reports(bundle, reports)
    assert codes(bundle.validate()) == {"report-invalid"}


def test_index_missing(bundle):
    (bundle.root / "reports" / "index.html").unlink()
    report = bundle.validate()
    assert codes(report) == {"report-invalid"}
    assert "reports/index.html" in issue(report, "report-invalid").message


@pytest.mark.parametrize(
    "resource, template",
    [
        ("documents", "reports/statements/{id}.html"),
        ("source_documents", "reports/statements/{doc_id}.html"),
        ("source_documents", "reports/statements/{id.html"),
        ("source_documents", "reports/statements/}{id}.html"),
        ("source_documents", "https://example.org/reports/{id}.html"),
        ("source_documents", "reports/statements/{id}.html?full"),
        ("source_documents", "reports\\statements\\{id}.html"),
        ("source_documents", "reports/statements/{id}.html#a\\b"),
        ("source_documents", "monitoring/{id}.html"),
        ("source_documents", "/reports/statements/{id}.html"),
        ("source_documents", "reports/../{id}.html"),
    ],
)
def test_template_invalid(bundle, resource, template):
    set_reports(bundle, [entry(links={resource: template})])
    assert codes(bundle.validate()) == {"report-link-invalid"}


def test_row_link_to_an_absent_file(bundle):
    (bundle.root / "reports" / "statements" / "doc-002.html").unlink()
    report = bundle.validate()
    assert codes(report) == {"report-link-invalid"}
    found = {i.resource: i for i in report.issues() if i.code == "report-link-invalid"}
    assert found["source_documents"].row_ids == ["doc-002"]
    assert "reports/statements/doc-002.html" in found["source_documents"].message
    assert found["inferred_statements"].row_ids == ["st-4", "st-5"]


def test_row_links_of_statements_follow_their_document(bundle):
    (bundle.root / "reports" / "statements" / "doc-001.html").unlink()
    report = bundle.validate()
    statements = [i for i in report.issues() if i.code == "report-link-invalid" and i.resource == "inferred_statements"]
    assert statements and statements[0].row_ids == ["st-1", "st-2", "st-3"]


def test_fragments_are_not_checked(bundle):
    set_reports(bundle, [entry(links={"inferred_claims": "reports/statements/index.html#{id}"})])
    assert codes(bundle.validate()) == set()


def test_values_are_percent_encoded(bundle):
    bundle.set_cell("inferred_actors", "actor-2", "canonical_name", "Rail & Co/Alpine")
    actors = bundle.root / "reports" / "actors"
    actors.mkdir()
    for row in bundle.rows("inferred_actors")[1:]:
        if row[0] != "actor-2":
            (actors / f"{row[1]}.html").write_text("<p></p>", encoding="utf-8")
    set_reports(bundle, [entry(), entry(step="Actors", links={"inferred_actors": "reports/actors/{canonical_name}.html"})])
    found = issue(bundle.validate(), "report-link-invalid")
    assert found.row_ids == ["actor-2"]
    assert "reports/actors/Rail%20%26%20Co%2FAlpine.html" in found.message  # the href, percent-encoded
    (actors / "Rail & Co").mkdir()
    (actors / "Rail & Co" / "Alpine.html").write_text("<p></p>", encoding="utf-8")  # the file, decoded
    assert codes(bundle.validate()) == set()


def test_a_null_value_gives_no_link(bundle):
    bundle.set_cell("source_documents", "doc-002", "title", "")
    set_reports(bundle, [entry(), entry(step="Titles",
                                        links={"source_documents": "reports/statements/{title}.html"})])
    report = bundle.validate()
    found = [i for i in report.issues() if i.code == "report-link-invalid"]
    assert len(found) == 1 and found[0].row_ids == ["doc-001"]  # doc-002, with no title, has no link
