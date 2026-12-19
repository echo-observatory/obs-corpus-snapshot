"""Revisions: snapshot.revisions, its entries and stale layers (section 4.5)."""

from __future__ import annotations

import pytest

from .conftest import codes, issue

MAP = {"revision": 1, "at": "2026-12-18T09:00:00Z", "tool": {"name": "docs-to-map", "version": "1.1.0"},
       "description": "Added claim_map.", "reads": ["inferred_claims.id", "inferred_claims.text"],
       "writes": ["claim_map", "reports/map/"], "settings": {"seed": 1998}}


def rev(n, writes, reads=(), name="manual", at=None, **extra):
    entry = {"revision": n, "at": at or f"2026-12-{18 + n}T10:00:00Z", "tool": {"name": name},
             "description": f"Revision {n}.", "reads": list(reads), "writes": list(writes)}
    if name != "manual":
        entry["tool"]["version"] = "1.0.0"
    return entry | extra


def set_revisions(bundle, revisions):
    bundle.edit(lambda d: d["snapshot"].__setitem__("revisions", revisions))


def test_no_revisions_is_valid(bundle):
    bundle.edit(lambda d: d["snapshot"].pop("revisions"))
    assert codes(bundle.validate()) == set()


def test_a_map_then_a_manual_merge(bundle):
    # The specification's example: the merge changes nothing the map read.
    set_revisions(bundle, [MAP, rev(2, ["inferred_actors", "inferred_claims.actor_id"])])
    assert codes(bundle.validate()) == set()


def test_items_may_name_what_a_revision_removed(bundle):
    set_revisions(bundle, [rev(1, ["claim_map", "reports/map/", "reports/", "claim-map.x", "reports/map/index.html"])])
    assert codes(bundle.validate()) == set()


@pytest.mark.parametrize(
    "revisions",
    [
        {"revision": 1},
        ["revision 1"],
        [rev(2, ["claim_map"])],
        [rev(1, ["claim_map"]), rev(3, ["claim_map"])],
        [rev(1, ["claim_map"]) | {"revision": "1"}],
        [rev(1, ["claim_map"]) | {"revision": True}],
        [rev(1, ["claim_map"], at="2026-12-19 10:00:00")],
        [rev(1, ["claim_map"], at="2026-10-28T10:00:00Z")],  # before created
        [rev(1, ["claim_map"], at="2026-12-20T10:00:00Z"), rev(2, ["claim_map"], at="2026-12-19T10:00:00Z")],
        [rev(1, ["claim_map"]) | {"tool": {"version": "1.0.0"}}],
        [rev(1, ["claim_map"]) | {"tool": {"name": "docs-to-map"}}],
        [rev(1, ["claim_map"]) | {"tool": "manual"}],
        [rev(1, ["claim_map"]) | {"description": ""}],
        [rev(1, [])],
        [rev(1, ["claim_map"]) | {"writes": "claim_map"}],
        [{k: v for k, v in rev(1, ["claim_map"]).items() if k != "reads"}],
        [rev(1, ["claim_map"], reads=["Inferred Claims"])],
        [rev(1, ["claim_map"], reads=["inferred_claims."])],
        [rev(1, ["claim_map"], reads=["inferred_claims.text/x"])],
        [rev(1, ["reports/../datapackage.json"])],
        [rev(1, ["reports//map/"])],
        [rev(1, ["monitoring/doc-001.html"])],
        [rev(1, [3])],
    ],
)
def test_revision_invalid(bundle, revisions):
    set_revisions(bundle, revisions)
    assert codes(bundle.validate()) == {"revision-invalid"}


def test_a_manual_revision_needs_no_version(bundle):
    set_revisions(bundle, [rev(1, ["inferred_actors.canonical_name"])])
    assert codes(bundle.validate()) == set()


def test_layer_stale(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims.text"])])
    report = bundle.validate()
    assert report.valid
    assert codes(report) == {"layer-stale"}
    message = issue(report, "layer-stale").message
    assert "revision 1" in message and "revision 2" in message and "inferred_claims.text" in message


def test_a_resource_overlaps_its_fields(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims"])])
    assert codes(bundle.validate()) == {"layer-stale"}


def test_written_again_by_a_later_revision(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims.text"]),
                           rev(3, ["claim_map", "reports/map/"], reads=["inferred_claims.text"], name="docs-to-map")])
    assert codes(bundle.validate()) == set()


def test_written_again_only_in_part(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims.text"]), rev(3, ["claim_map"], name="docs-to-map")])
    assert codes(bundle.validate()) == {"layer-stale"}  # reports/map/ is still the old one


def test_written_again_by_the_revision_that_changed_its_input(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims.text", "claim_map", "reports/"])])
    assert codes(bundle.validate()) == set()  # a resource covers its fields, a folder what it holds


def test_no_stale_check_on_invalid_revisions(bundle):
    set_revisions(bundle, [MAP, rev(2, ["inferred_claims.text"]), rev(4, ["claim_map"])])
    assert codes(bundle.validate()) == {"revision-invalid"}
