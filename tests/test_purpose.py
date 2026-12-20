"""Purpose (section 4.7) and the purpose() helper."""

from __future__ import annotations

import pytest

from obs_corpus_snapshot import purpose
from obs_corpus_snapshot.rules import RULES

from .conftest import codes, issue


def _add_outlets(bundle, **resource):
    bundle.edit(lambda d: d["resources"].append({
        "name": "outlets", "description": "One row per outlet.", "sharing": "public", "type": "table", "path": "data/outlets.csv", "format": "csv",
        "mediatype": "text/csv", "encoding": "utf-8", **resource,
        "schema": {"fields": [{"name": "id", "type": "string", "description": "Outlet id."},
                              {"name": "name", "type": "string", "description": "Outlet name.", "purpose": "analysis"}],
                   "primaryKey": ["id"]}}))
    (bundle.root / "data" / "outlets.csv").write_text("id,name\nqlm,Le Quotidien Lémanique\n", encoding="utf-8")


def test_the_example_is_valid_with_a_method_field(bundle):
    # inference_profile, a flex field, is there for the method.
    assert codes(bundle.validate(strict=True)) == set()
    assert purpose(bundle.descriptor())["fields"]["inferred_statements.inference_profile"] == "method"


def test_helper_on_the_example(bundle):
    found = purpose(bundle.descriptor())
    fields = found["fields"]
    assert fields["inferred_claims.text"] == fields["source_documents.title"] == "analysis"
    assert fields["inferred_statements.char_start"] == fields["inferred_claims.id"] == "method"
    assert fields["source_documents.paywalled"] == "analysis"          # a flex field without one
    assert found["corpus_attributes"] == {"country": "analysis", "topic_anchor": "analysis"}


def test_helper_precedence():
    descriptor = {
        "resources": [
            {"name": "inferred_statements", "purpose": "analysis",      # ignored: a standard resource carries none
             "schema": {"fields": [{"name": "inference_version", "purpose": "analysis"},   # section 5 wins
                                   {"name": "sentiment", "purpose": "method"}, {"name": "tone"}]}},
            {"name": "outlets", "purpose": "method",
             "schema": {"fields": [{"name": "id"}, {"name": "name", "purpose": "analysis"}, {"name": "x", "purpose": "other"}]}},
        ],
        "snapshot": {"corpus_attributes": [{"name": "a", "purpose": "method"}, {"name": "b"}, {"name": "c", "purpose": 1}]},
    }
    assert purpose(descriptor) == {
        "fields": {"inferred_statements.inference_version": "method", "inferred_statements.sentiment": "method",
                   "inferred_statements.tone": "analysis",
                   "outlets.id": "method", "outlets.name": "analysis", "outlets.x": "method"},  # an invalid own value falls back
        "corpus_attributes": {"a": "method", "b": "analysis", "c": "analysis"},
    }


def test_every_standard_field_has_a_purpose_in_2_1():
    for resource in RULES[(2, 1)].resources.values():
        assert all(f.purpose in ("analysis", "method") for f in resource.fields), resource.name
    for resource in RULES[(2, 0)].resources.values():
        assert all(f.purpose is None for f in resource.fields), resource.name


def test_a_standard_field_may_repeat_its_purpose(bundle):
    bundle.edit_field("inferred_claims", "inference_version", lambda f: f.__setitem__("purpose", "method"))
    bundle.edit_field("inferred_claims", "text", lambda f: f.__setitem__("purpose", "analysis"))
    assert codes(bundle.validate()) == set()


def test_a_standard_field_cannot_change_its_purpose(bundle):
    bundle.edit_field("inferred_claims", "inference_version", lambda f: f.__setitem__("purpose", "analysis"))
    found = issue(bundle.validate(), "field-definition-mismatch")
    assert found.field == "inference_version" and "method" in found.message


@pytest.mark.parametrize(
    "change, code",
    [
        (lambda b: b.edit_field("source_documents", "paywalled", lambda f: f.__setitem__("purpose", "technical")),
         "field-definition-invalid"),
        (lambda b: b.edit_field("inferred_claims", "text", lambda f: f.__setitem__("purpose", "main")),
         "field-definition-invalid"),
        (lambda b: b.edit(lambda d: b.resource(d, "inferred_actors").__setitem__("purpose", "method")),
         "resource-definition-invalid"),
        (lambda b: b.edit(lambda d: d["snapshot"]["corpus_attributes"][0].__setitem__("purpose", ["method"])),
         "descriptor-property-invalid"),
    ],
)
def test_purpose_invalid(bundle, change, code):
    change(bundle)
    assert codes(bundle.validate()) == {code}


def test_an_extra_resource_gives_its_fields_a_purpose(bundle):
    _add_outlets(bundle, purpose="method")
    assert codes(bundle.validate()) == set()
    assert purpose(bundle.descriptor())["fields"]["outlets.id"] == "method"
    assert purpose(bundle.descriptor())["fields"]["outlets.name"] == "analysis"


def test_an_extra_resource_with_an_unknown_purpose(bundle):
    _add_outlets(bundle, purpose="noise")
    assert codes(bundle.validate()) == {"resource-definition-invalid"}


def test_2_0_defines_no_purpose(bundle):
    # In a 2.0 bundle, purpose is a property like any other: not checked.
    bundle.edit(lambda d: d["snapshot"].__setitem__("spec_version", "2.0.0"))
    bundle.edit_field("inferred_claims", "inference_version", lambda f: f.__setitem__("purpose", "anything"))
    bundle.edit(lambda d: bundle.resource(d, "inferred_actors").__setitem__("purpose", "method"))
    assert codes(bundle.validate()) == set()
