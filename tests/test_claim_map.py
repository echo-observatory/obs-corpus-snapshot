"""Conventional resources (section 5.5): claim_map."""

from __future__ import annotations

import pytest

from obs_corpus_snapshot import purpose, sharing

from .conftest import codes, issue


def test_the_example_carries_a_claim_map(bundle):
    report = bundle.validate(strict=True)
    assert codes(report) == set() and report.stats["rows"]["claim_map"] == 4


def test_it_is_optional(bundle):
    bundle.edit(lambda d: d["resources"].remove(bundle.resource(d, "claim_map")))
    (bundle.root / "data" / "claim_map.csv").unlink()
    bundle.edit(lambda d: d["snapshot"]["revisions"].pop())     # the revision that wrote it
    assert codes(bundle.validate(strict=True)) == set()


@pytest.mark.parametrize(
    "change, code",
    [
        (lambda b: b.edit_field("claim_map", "x", lambda f: f.__setitem__("type", "string")), "field-definition-mismatch"),
        (lambda b: b.edit_field("claim_map", "cluster", lambda f: f["constraints"].pop("minimum")), "field-definition-mismatch"),
        (lambda b: b.edit_field("claim_map", "radius", lambda f: f.__setitem__("purpose", "analysis")), "field-definition-mismatch"),
        (lambda b: b.edit(lambda d: b.resource(d, "claim_map")["schema"].__setitem__("primaryKey", ["x"])), "key-definition-mismatch"),
        (lambda b: b.edit(lambda d: b.resource(d, "claim_map")["schema"].pop("foreignKeys")), "key-definition-mismatch"),
        (lambda b: b.edit(lambda d: b.resource(d, "claim_map").__setitem__("path", "data/map.csv")), "resource-definition-invalid"),
    ],
)
def test_it_follows_its_definition(bundle, change, code):
    change(bundle)
    assert code in codes(bundle.validate())


def test_a_required_column_is_missing(bundle):
    bundle.drop_column("claim_map", "radius")
    assert codes(bundle.validate()) == {"field-missing"}


def test_values(bundle):
    bundle.set_cell("claim_map", "claim-1", "radius", "0")
    bundle.set_cell("claim_map", "claim-2", "cluster", "-2")
    bundle.set_cell("claim_map", "claim-3", "claim_id", "claim-99")
    report = bundle.validate()
    assert codes(report) == {"cell-invalid", "dangling-reference", "claim-map-incomplete"}
    assert {i.field for i in report.errors if i.code == "cell-invalid"} == {"radius", "cluster"}
    assert issue(report, "dangling-reference").row_ids == ["claim-99"]      # rows named by claim_id
    assert issue(report, "claim-map-incomplete").row_ids == ["claim-3"]


def test_a_claim_without_a_row(bundle):
    rows = bundle.rows("claim_map")
    bundle.write_rows("claim_map", [r for r in rows if r[0] != "claim-4"])
    report = bundle.validate()
    assert report.valid and codes(report) == {"claim-map-incomplete"}
    found = issue(report, "claim-map-incomplete")
    assert (found.resource, found.row_ids, found.count) == ("inferred_claims", ["claim-4"], 1)


def test_further_columns_are_flex_fields_with_the_resource_labels(bundle):
    bundle.edit(lambda d: bundle.resource(d, "claim_map").__setitem__("purpose", "method"))
    bundle.add_column("claim_map", {"name": "distance", "type": "number", "description": "Flex: distance to the centre."}, "1.5")
    bundle.edit_field("claim_map", "distance", lambda f: f.pop("sharing"))
    assert codes(bundle.validate(strict=True)) == set()
    descriptor = bundle.descriptor()
    assert sharing(descriptor)["fields"]["claim_map.distance"] == "public"           # the resource's label
    found = purpose(descriptor)["fields"]
    assert (found["claim_map.distance"], found["claim_map.x"], found["claim_map.radius"]) == ("method", "analysis", "method")


def test_in_a_2_0_bundle_it_is_an_extra_resource(bundle):
    # Names are those of the declared version (section 6.2): no definition to follow, no warning.
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", "2.0.0"))
    bundle.edit_field("claim_map", "x", lambda f: f.__setitem__("type", "string"))
    rows = bundle.rows("claim_map")
    bundle.write_rows("claim_map", rows[:-1])
    assert codes(bundle.validate()) == set()
