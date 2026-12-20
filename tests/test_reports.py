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


def links(report, resource):
    """The stats of the templates linking `resource`: (rows with a value for every placeholder, rows linked)."""
    return [(l["rows"], l["linked"]) for l in report.stats["report_links"] if l["resource"] == resource]


def test_a_row_whose_page_is_absent_has_no_link(bundle):
    # Not an error: a report need not show every row (section 4.4). The stats count the rows linked.
    (bundle.root / "reports" / "statements" / "doc-002.html").unlink()
    report = bundle.validate()
    assert codes(report) == set()
    assert links(report, "source_documents") == [(2, 1)]
    statements = len(bundle.rows("inferred_statements")) - 1
    assert links(report, "inferred_statements") == [(statements, statements - 2)]   # st-4 and st-5 are doc-002's
    assert {"report": STATEMENTS_REPORT, "resource": "source_documents", "template": "reports/statements/{id}.html",
            "rows": 2, "linked": 1} in report.stats["report_links"]


def test_a_value_that_breaks_the_path_rules(bundle):
    bundle.set_cell("inferred_actors", "actor-2", "canonical_name", "..")
    set_reports(bundle, [entry(), entry(step="Actors", links={"inferred_actors": "reports/{canonical_name}/index.html"})])
    found = issue(bundle.validate(), "report-link-invalid")
    assert found.row_ids == ["actor-2"] and ".. segments" in found.message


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
    actors_count = len(bundle.rows("inferred_actors")) - 1
    # The href is percent-encoded (Rail%20%26%20Co%2FAlpine.html), and leads to the file of the decoded path.
    (actors / "Rail%20%26%20Co%2FAlpine.html").write_text("<p></p>", encoding="utf-8")   # not that one
    report = bundle.validate()
    assert codes(report) == set() and links(report, "inferred_actors") == [(actors_count, actors_count - 1)]
    (actors / "Rail & Co").mkdir()
    (actors / "Rail & Co" / "Alpine.html").write_text("<p></p>", encoding="utf-8")  # the file, decoded
    report = bundle.validate()
    assert codes(report) == set() and links(report, "inferred_actors") == [(actors_count, actors_count)]


def test_a_null_value_gives_no_link(bundle):
    bundle.set_cell("source_documents", "doc-002", "title", "")
    set_reports(bundle, [entry(), entry(step="Titles",
                                        links={"source_documents": "reports/statements/{title}.html"})])
    report = bundle.validate()
    assert codes(report) == set()
    # doc-002, with no title, has no link; doc-001's leads to no file, so it has none either.
    assert links(report, "source_documents") == [(2, 2), (1, 0)]
