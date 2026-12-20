"""Sharing labels (section 4.6) and the sharing() helper."""

from __future__ import annotations

import pytest

from obs_corpus_snapshot import sharing

from .conftest import EXAMPLE, codes, issue

FILES = ["datapackage.json", "data/source_documents.csv", "reports/index.html", "reports/statements/doc-001.html", "notes.txt"]


def test_the_example_labels_everything(bundle):
    assert codes(bundle.validate(strict=True)) == set()


def test_helper_on_the_example(bundle):
    labels = sharing(bundle.descriptor(), FILES)
    assert labels["fields"]["source_documents.text"] == "restricted"
    assert labels["fields"]["source_documents.title"] == "public"
    assert labels["fields"]["inferred_statements.text"] == "restricted"
    assert labels["fields"]["inferred_claims.text"] == "public"
    assert labels["corpus_attributes"] == {"country": "public", "topic_anchor": "public"}
    assert labels["files"] == {
        "datapackage.json": "public",  # the descriptor is public; data tables take no file label
        "reports/index.html": "restricted",
        "reports/statements/doc-001.html": "restricted",
        "notes.txt": "restricted",  # unlisted
    }


def test_helper_precedence():
    descriptor = {
        "resources": [
            {"name": "source_documents", "sharing": "public",  # ignored: a standard resource carries no label
             "schema": {"fields": [{"name": "id", "sharing": "public"}, {"name": "text"}]}},
            {"name": "outlets", "sharing": "public",
             "schema": {"fields": [{"name": "id"}, {"name": "notes", "sharing": "restricted"}, {"name": "x", "sharing": "secret"}]}},
        ],
        "snapshot": {"corpus_attributes": [{"name": "a", "sharing": "public"}, {"name": "b"}],
                     "files": [{"path": "reports/", "sharing": "restricted"}, {"path": "reports/index.html", "sharing": "public"},
                               {"path": "reports/map/", "sharing": "public"}]},
    }
    labels = sharing(descriptor, ["reports/index.html", "reports/claims/index.html", "reports/map/data/map.json"])
    assert labels["fields"] == {
        "source_documents.id": "public", "source_documents.text": "restricted",
        "outlets.id": "public", "outlets.notes": "restricted", "outlets.x": "public",  # an invalid own label falls back to the resource's
    }
    assert labels["corpus_attributes"] == {"a": "public", "b": "restricted"}
    assert labels["files"] == {"reports/index.html": "public", "reports/claims/index.html": "restricted",
                               "reports/map/data/map.json": "public"}  # the longest matching path wins


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.edit_field("source_documents", "title", lambda f: f.__setitem__("sharing", "private")),
        lambda b: b.edit(lambda d: b.resource(d, "inferred_actors").__setitem__("sharing", "public")),
        lambda b: b.edit(lambda d: d["snapshot"]["corpus_attributes"][0].__setitem__("sharing", "open")),
        lambda b: b.edit(lambda d: d["snapshot"].__setitem__("files", {"reports/": "restricted"})),
        lambda b: b.edit(lambda d: d["snapshot"].__setitem__("files", ["reports/"])),
        lambda b: b.edit(lambda d: d["snapshot"]["files"].append({"path": "reports/../x", "sharing": "public"})),
        lambda b: b.edit(lambda d: d["snapshot"]["files"].append({"path": "reports\\index.html", "sharing": "public"})),
        lambda b: b.edit(lambda d: d["snapshot"]["files"].append({"path": "reports/index.html"})),
        lambda b: b.edit(lambda d: d["snapshot"]["files"].append({"path": "", "sharing": "public"})),
    ],
)
def test_sharing_invalid(bundle, change):
    change(bundle)
    report = bundle.validate()
    assert not report.valid
    # When snapshot.files is unusable as a whole, the files it would label are also reported as unlabelled.
    assert "sharing-invalid" in codes(report) and codes(report) <= {"sharing-invalid", "sharing-undeclared"}


def test_unlabelled_fields(bundle):
    for name in ("title", "url"):
        bundle.edit_field("source_documents", name, lambda f: f.pop("sharing"))
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"sharing-undeclared"}
    found = issue(report, "sharing-undeclared")
    assert (found.resource, found.count) == ("source_documents", 2)
    assert "title, url" in found.message and "restricted" in found.message


def test_unlabelled_attribute(bundle):
    bundle.edit(lambda d: d["snapshot"]["corpus_attributes"][0].pop("sharing"))
    assert "country" in issue(bundle.validate(), "sharing-undeclared").message


def test_unlabelled_files(bundle):
    bundle.edit(lambda d: d["snapshot"].pop("files"))
    found = issue(bundle.validate(), "sharing-undeclared")
    assert found.count == 4 and "reports/index.html" in found.message


def test_an_extra_resource_labels_its_fields(bundle):
    bundle.edit(lambda d: d["resources"].append({
        "name": "outlets", "description": "One row per outlet.", "sharing": "public", "type": "table", "path": "data/outlets.csv", "format": "csv",
        "mediatype": "text/csv", "encoding": "utf-8",
        "schema": {"fields": [{"name": "id", "type": "string", "description": "Outlet id."}], "primaryKey": ["id"]}}))
    (bundle.root / "data" / "outlets.csv").write_text("id\nqlm\n", encoding="utf-8")
    assert codes(bundle.validate()) == set()


def test_system_files_need_no_label(bundle):
    (bundle.root / ".DS_Store").write_bytes(b"\0")
    (bundle.root / "__MACOSX").mkdir()
    (bundle.root / "__MACOSX" / "._datapackage.json").write_bytes(b"\0")
    assert codes(bundle.validate()) == set()


def test_unlabelled_counts_as_restricted_in_the_helper():
    labels = sharing({"resources": [{"name": "inferred_claims", "schema": {"fields": [{"name": "text"}]}}]}, ["a.txt"])
    assert labels == {"fields": {"inferred_claims.text": "restricted"}, "corpus_attributes": {}, "files": {"a.txt": "restricted"}}
