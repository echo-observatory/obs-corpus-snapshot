# obs-corpus-snapshot

Reference validator for the **Observatory Corpus Snapshot Specification** of the DTU RSO Observatory, and the specification itself.

A snapshot is a zip (or a folder) holding a corpus of source documents together with the actors, statements and claims inferred from them, as a [Frictionless Data Package v2](https://datapackage.org/). The specification, [snapshot-specification-2.1.md](snapshot-specification-2.1.md), describes the format for the people and AI agents who produce or read snapshots. This package checks that a bundle conforms to it. Where the two disagree, the validator is the reference (specification, section 7).

**Version 2.1.0 is a draft, on `main`, not released.** Bundles conform to 2.0.0 until it is: the specification and the validator of 2.0.0 are at the tag `v2.0.0`, which producers install. This version of the validator checks bundles of major version 2 only. Bundles of specification 1.0.0 are checked by the validator at the tag `v1.0.0`, with the specification of that version.

## Install

From a clone of this repository:

```sh
pip install .
```

Requires Python 3.10 or later. The only dependency is frictionless-py (`>=5.19,<6`).

## Validate a bundle

```sh
snapshot-validate swiss-dailies_20261029T101100Z.zip    # a zip, a bundle folder or a datapackage.json
snapshot-validate path/to/bundle --json                  # machine-readable report
snapshot-validate bundle.zip --strict --allow statement-set-aside   # producers' CI
```

| Exit code | Meaning |
| --- | --- |
| 0 | Valid (in `--strict` mode: no warnings either, except allowed ones) |
| 1 | The bundle has errors |
| 2 | The path cannot be read |

A report lists each problem once, with the number of occurrences and the first affected ids:

```text
bundle.zip: INVALID (2 errors, 1 warning)
error   cell-invalid  inferred_statements.inferred_at
        timestamps are written exactly YYYY-MM-DDTHH:MM:SSZ, e.g. 2026-10-29T10:11:00Z (found '2026-10-29T9:30:00Z')
        ids: st-1
error   dangling-reference  inferred_claims.actor_id
        actor_id points to no row of inferred_actors (id)
        ids: claim-4
warning statement-set-aside  inferred_statements.claim_status
        statements set aside by claim inference (section 2, rule 3)
        ids: st-4
rows: source_documents 2, inferred_actors 3, inferred_statements 5, inferred_claims 4
```

Every code is explained in section 7 of the specification. Warnings never make a bundle invalid; `--strict` turns them into errors, and `--allow CODE` (repeatable) exempts the ones a pipeline produces by design.

## From Python

```python
from obs_corpus_snapshot import validate

report = validate("swiss-dailies_20261029T101100Z.zip")
if not report.valid:
    for issue in report.errors:
        print(issue.code, issue.resource, issue.field, issue.count, issue.message, issue.row_ids)

report.to_dict()                                         # or to_json(), format_text()
validate("bundle.zip", strict=True, allow=["statement-set-aside"])

from obs_corpus_snapshot import sharing                  # what may leave the data boundary (section 4.6)
labels = sharing(descriptor, files=["reports/index.html"])
labels["fields"]["inferred_claims.text"]                 # "public" or "restricted"; unlabelled counts as restricted

from obs_corpus_snapshot import purpose                  # what to offer an analyst by default (section 4.7)
purpose(descriptor)["fields"]["inferred_claims.inference_version"]   # "method"; "analysis" when not marked
```

## Producing a snapshot

Start from the example in [`examples/swiss-dailies/`](examples/swiss-dailies/): its `datapackage.json` is Appendix A of the specification, and [`examples/make_swiss_dailies.py`](examples/make_swiss_dailies.py) is a minimal producer that writes it. Then validate with `--strict`.

The rules most often gotten wrong, all checked by the validator:

- Four tables at fixed paths, named after their resource: `data/source_documents.csv`, `data/inferred_actors.csv`, `data/inferred_statements.csv`, `data/inferred_claims.csv`. Zip the folder's contents, not the folder.
- CSV: UTF-8 without a byte order mark, comma, `"` quotes, `\n` line endings (Python: `csv.writer(fh, lineterminator="\n")` on a file opened with `newline=""`). An empty cell is a null.
- Values: timestamps `YYYY-MM-DDTHH:MM:SSZ` in UTC, dates `YYYY-MM-DD`, booleans `true`/`false`, lists as JSON arrays.
- Offsets (`char_start`, `char_end`, `source_text_length`) count Unicode code points, like Python `str` indices, not bytes or UTF-16 units.
- Statement and claim texts are in English, whatever the language of the document.
- Reports and other files for a person go under `reports/`, with `reports/index.html` as the page to open first; `snapshot.reports` lists them, and its link templates must lead every row to a file of the bundle (section 4.4).
- Software that changes a bundle after its creation (a map, a correction) appends an entry to `snapshot.revisions`, saying what it read and wrote, and keeps the earlier entries as they are (section 4.5).
- Every field, corpus attribute and file outside the data tables carries a sharing label, `public` or `restricted` (field property and attribute key `sharing`, and `snapshot.files` for files); anything unlabelled counts as restricted. The descriptor itself is public: no restricted content in descriptions (section 4.6).
- Fields that are there to retrace the method, not to be analysed (a tool's settings, a version, an internal status), carry `"purpose": "method"`, so that consumers don't offer them to an analyst by default; standard fields have theirs in section 5 (section 4.7).
- A map of the claims goes in the conventional resource `claim_map` (`data/claim_map.csv`): optional, but when present, with the fields, types and keys of section 5.5, and written as a revision (section 4.5).
- In the descriptor, every field has a `type` and a non-empty `description`, and every resource SHOULD have a `description` too, written for a reader who knows nothing of the producer, an AI agent included (start from Appendix A's); standard fields keep the types, formats, `required` constraints and keys of Appendix A; no `dialect`, `missingValues`, `fieldsMatch`, `trueValues` or other representation options.

## Development

```sh
pip install -e ".[test]"
pytest
```

Or, with [uv](https://docs.astral.sh/uv/) and the exact dependency versions pinned in `uv.lock`: `uv sync --extra test`, then `uv run pytest`. Programs that install the validator at a tag, such as `obs-corpus-assembler`, use `uv sync --frozen`, which needs `uv.lock`.

- `src/obs_corpus_snapshot/rules.py`: what the specification defines (standard resources and fields, formats, issue codes), per version.
- `src/obs_corpus_snapshot/validator.py`: the checks; `report.py`: issues and reports; `cli.py`: the command line.
- `tests/`: one or more tests per issue code. Two tests tie the code to the specification: Appendix A must equal the example descriptor, and the code tables of sections 7.1 and 7.2 and the field tables of section 5 must match `rules.py`. Change them together.

The package version and the specification version are separate: `snapshot-validate --version` prints both.
