"""The example bundle is valid, and the specification agrees with the code."""

from __future__ import annotations

import json
import re

from obs_corpus_snapshot import ERROR_CODES, WARNING_CODES, validate
from obs_corpus_snapshot.rules import LATEST_SPEC_VERSION, RULES, RULES_2_0

from .conftest import EXAMPLE, SPEC


def spec_text() -> str:
    return SPEC.read_text(encoding="utf-8")


def test_example_is_valid_without_warnings():
    report = validate(EXAMPLE)
    assert report.valid, report.format_text()
    assert report.warnings == []
    assert report.spec_version == LATEST_SPEC_VERSION == "2.1.0"
    assert report.stats["rows"] == {
        "source_documents": 2,
        "inferred_actors": 3,
        "inferred_statements": 5,
        "inferred_claims": 4,
        "claim_map": 4,
    }


def test_example_as_zip_and_as_descriptor(bundle, tmp_path):
    assert validate(bundle.zip(tmp_path / "swiss-dailies_20261029T101100Z.zip")).valid
    assert validate(bundle.descriptor_path).valid


def test_appendix_a_is_the_example_descriptor():
    block = re.search(r"```json\n(.*?)```", spec_text().split("## Appendix A")[1], re.S).group(1)
    example = json.loads((EXAMPLE / "datapackage.json").read_text(encoding="utf-8"))
    assert json.loads(block) == example


def _table_codes(section: str) -> list[str]:
    text = spec_text().split(section)[1].split("\n### ")[0]
    return re.findall(r"^\| `([a-z-]+)` \|", text, re.M)


def test_error_and_warning_tables_match_the_code():
    assert _table_codes("### 7.1 Errors") == list(ERROR_CODES)
    assert _table_codes("### 7.2 Warnings") == list(WARNING_CODES)


def test_field_tables_match_the_rules():
    text = spec_text()
    latest = RULES[tuple(int(x) for x in LATEST_SPEC_VERSION.split(".")[:2])]
    for resource in [*latest.resources.values(), *latest.conventional_resources.values()]:
        section = re.search(rf"### 5\.\d [^\n]*\(`{resource.name}`\)\n(.*?)\n### ", text + "\n### ", re.S).group(1)
        rows = re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \| (required|conventional) \| (yes|no) \| (analysis|method) \|",
                          section, re.M)
        assert [r[0] for r in rows] == [f.name for f in resource.fields], resource.name
        for (name, _, status, null, purpose), spec in zip(rows, resource.fields):
            assert (status == "required") == spec.required, name
            assert (null == "yes") == spec.nullable, name
            assert purpose == spec.purpose, name


def test_rules_of_2_0_stay_for_2_0_bundles():
    # A minor version adds; the earlier one keeps its standard names (section 8, rule 4).
    added = {f.name for f in RULES[(2, 1)].resources["source_documents"].fields} - \
        {f.name for f in RULES_2_0.resources["source_documents"].fields}
    assert added == {"author", "author_source", "license"}
