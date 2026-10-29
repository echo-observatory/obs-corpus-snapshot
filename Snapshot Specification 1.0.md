# Observatory Corpus Snapshot Specification 1.0

Oct 29, 2026

## 1. Purpose and scope

A **snapshot** is a self-contained, archivable bundle holding a corpus of source documents and everything inferred from them (inferred actors, inferred statements and inferred claims) at one point in time. This specification fixes its format so that any conforming producer's output can be read by any conforming consumer, with the spec version as the only coordination needed between them.

In scope:

- the file layout and serialisation of a snapshot;
- the four mandatory resources and their standard fields;
- how producers add and document extra information (flex fields);
- the validation rules shared by producers and consumers;
- versioning of this specification.

Out of scope for 1.0 (see section 10): id stability across snapshots, monitoring of actor reconciliation, and the inference methods themselves. The specification is deliberately neutral about which tools perform inference; tool names appear only as data.

The key words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are used as in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119). A **producer** is software that writes snapshots, a **consumer** is software that reads them, and the **validator** is the shared implementation of section 7 that both run.

## 2. Concepts

Inferred statements are extracted from source documents and grouped into inferred claims; each inferred claim is attributed to exactly one inferred actor.

&#91;embedded content: data model · 4 resources, 3 foreign keys\]

Each statement points to one document and at most one claim; a statement's actor is reached only through its claim.

| Term | Definition |
| --- | --- |
| Corpus | A named, evolving collection of source documents for one case, identified by a slug (e.g. `swiss-dailies`). |
| Snapshot | The corpus and everything inferred from it at one moment. Identified by the pair (corpus slug, creation timestamp). Always complete, never a delta. |
| Source document | A text as ingested (article, post, …), with its full text and a reference to the system it came from. |
| Inferred statement | A short statement inferred from one excerpt of one source document by the statement inference process. *Statement* for short. |
| Raw actor alias | A name for the speaker of an inferred statement as output by statement inference, before reconciliation. |
| Inferred claim | One or more similar inferred statements by the same inferred actor over a short period, restated as one text by the claim inference process. *Claim* for short. |
| Inferred actor | The reconciled speaker of an inferred claim (a person or an organisation), produced by claim inference. *Actor* for short. |
| Statement inference | The process that turns source documents into inferred statements (at the time of writing: Karaage). |
| Claim inference | The process that turns inferred statements into inferred claims and inferred actors, including actor reconciliation. |

Attribution rules:

1. Actor attribution lives on claims only. The actor of a statement is the actor of its claim.
2. A statement belongs to at most one claim, and normally to exactly one. Single-statement claims are expected and common.
3. A statement in no claim has been deliberately set aside by claim inference; it is kept for monitoring and has no actor.
4. A claim may group statements from several source documents.
5. How claim inference groups statements (time window, similarity, reconciliation) is up to the producer and is described in prose in the descriptor (section 4).

## 3. Bundle format

A snapshot is a [Frictionless Data Package v2](https://datapackage.org/standard/data-package/): a `datapackage.json` descriptor plus four UTF-8 CSV files, distributed as one zip.

### 3.1 Layout

```
datapackage.json
data/source_documents.csv
data/inferred_actors.csv
data/inferred_statements.csv
data/inferred_claims.csv
monitoring/            optional, see source_documents.monitoring_report_path
```

- The five paths above are fixed (MUST), so a consumer can read the tables without parsing the descriptor.
- The bundle is distributed as a zip with `datapackage.json` at the archive root, not inside an enclosing folder. The unpacked folder is an equally valid form.
- Recommended file name: `<corpus slug>_<created as YYYYMMDDTHHMMSSZ>.zip`, e.g. `swiss-dailies_20261029T101100Z.zip`.
- The bundle MAY contain other files (a README, for instance). Consumers MUST ignore files they do not know.

### 3.2 CSV dialect

- UTF-8 without byte order mark.
- [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180): comma delimiter, `"` as quote character, quotes doubled inside quoted fields, any field containing a comma, quote or line break quoted, `\n` as line terminator. Python's `csv.writer(fh, lineterminator="\n")` on a file opened with `newline=""` produces exactly this.
- The first row is the header. Its column names and order MUST equal the field list declared for that resource in the descriptor.
- An empty cell is a null. A string field therefore cannot hold an empty string; producers write null for "no value".

### 3.3 Value conventions

- **Ids** are non-empty strings, unique within their resource. Any scheme works (integers written as strings, UUIDs, reused external ids). In 1.0 an id has no meaning outside its snapshot (section 10).
- **Timestamps** are UTC, written exactly `YYYY-MM-DDTHH:MM:SSZ` (e.g. `2026-10-29T10:11:00Z`). Standard datetime fields declare `"type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ"`, which makes frictionless-py reject any other form (offsets, missing `Z`, fractional seconds). `published_at` is the one exception (section 5.1).
- **Lists** use the `array` type: a JSON array in the cell, e.g. `["The minister", "Jane Doe"]`, CSV-quoted.
- **Booleans** are `true` / `false`.

### 3.4 Text and character offsets

A statement points into its source document with `char_start` and `char_end`:

- Offsets count **Unicode code points**, i.e. Python `str` indices. Not bytes, and not UTF-16 code units: JavaScript and Java string indices differ from Python's on characters outside the Basic Multilingual Plane, such as emoji.
- Offsets are 0-based and end-exclusive: the excerpt is `text[char_start:char_end]`.
- `source_text_length` is the length, in the same unit, of the document text the statement was inferred from.
- Producers SHOULD normalise document text before statement inference (Unicode NFC, `\n` line endings), so that later rewrites of the file do not shift offsets.
- If a document's text changes after inference (shortened, cleaned, summarised), its statements keep their original offsets and `source_text_length`. Offsets are then approximate, and consumers locate the excerpt by rescaling (section 9.1).

## 4. Descriptor

`datapackage.json` carries the snapshot's identity, its provenance and the definition of every field. It MUST be self-contained: schemas are written inline, never referenced by URL, so a bundle validates offline.

### 4.1 Standard Data Package properties

| Property | Status | Content |
| --- | --- | --- |
| `$schema` | MUST | `https://datapackage.org/profiles/2.0/datapackage.json` |
| `name` | MUST | Corpus slug, matching `^[a-z0-9][a-z0-9._-]*$`. Identical for all snapshots of one corpus. |
| `created` | MUST | Snapshot creation timestamp, format of section 3.3. |
| `resources` | MUST | The four resources of section 5, plus any extra resources (section 6.4). |
| `title` | SHOULD | Human-readable corpus name. |
| `description` | MAY | Free text about the corpus. |

Other Data Package properties (`licenses`, `sources`, `contributors`, `keywords`, …) MAY be used with their standard meaning.

### 4.2 The `snapshot` object

Everything specific to this specification sits under one custom top-level property, `snapshot`.

| Property | Status | Content |
| --- | --- | --- |
| `spec_version` | MUST | Version of this specification the bundle conforms to, e.g. `"1.0.0"` (section 8). |
| `producer.name` | MUST | Name of the software that assembled the bundle. |
| `producer.version` | MUST | Its version. |
| `statement_inference.description` | SHOULD | Prose: how statements were inferred (tool, model, settings). |
| `claim_inference.description` | SHOULD | Prose: how statements were grouped into claims (time window, similarity) and how actors were reconciled. |
| `corpus_attributes` | MAY | List of corpus-level flex attributes, each an object with `name`, `value` and `description`. |

`statement_inference` and `claim_inference` MAY carry further keys (parameters, model names); consumers MUST NOT rely on them. In `corpus_attributes`, `name` MUST match `^[a-z][a-z0-9_]*$` and be unique in the list, `value` is any JSON value, and `description` MUST be a non-empty string.

### 4.3 Resource objects

Each resource MUST declare `name`, `"type": "table"`, `path`, `"format": "csv"`, `"mediatype": "text/csv"`, `"encoding": "utf-8"` and an inline `schema`. Each field in a schema MUST declare `name`, `type` and a non-empty `description`; it MAY declare `title`, `format`, `constraints` and `example`. Appendix A shows a complete descriptor.

## 5. Resources

A snapshot has exactly four required resources, each stored in a fixed file:

| Resource name | File | One row per |
| --- | --- | --- |
| `source_documents` | `data/source_documents.csv` | source document |
| `actors` | `data/inferred_actors.csv` | inferred actor |
| `statements` | `data/inferred_statements.csv` | inferred statement |
| `claims` | `data/inferred_claims.csv` | inferred claim |

Foreign keys and descriptor entries use the resource names. In the field tables below, **Status** *required* means the column MUST be present; *conventional* means the column MAY be present and, if it is, MUST have this name, type and meaning. **Null** says whether a cell may be empty. Every table may also carry flex fields (section 6).

### 5.1 Source documents (`source_documents`)

One row per source document. Primary key: `id`.

| Field | Type | Status | Null | Description |
| --- | --- | --- | --- | --- |
| `id` | string | required | no | Document id, unique in the snapshot. |
| `text` | string | required | no | Full text of the document, the reference for statement offsets (section 3.4). |
| `origin_system` | string | required | no | System the document was obtained from (an API, a scraper, an archive), e.g. `newsapi`. One spelling per system. |
| `origin_id` | string | required | no | Id of the document in `origin_system`. The pair (`origin_system`, `origin_id`) SHOULD be unique. |
| `type` | string | required | no | Kind of document. Open list; known value: `article`. New values SHOULD be lowercase snake\_case, e.g. `social_media_post`. |
| `updated_at` | datetime | required | no | Last time the document was created or modified in the corpus. |
| `published_at` | datetime or date | conventional | yes | Publication time. Declared as `date` (format `YYYY-MM-DD`) when only the day is known; consumers read the declared type. |
| `title` | string | conventional | yes | Headline or title. |
| `url` | string, `format: uri` | conventional | yes | Public URL of the document. |
| `outlet` | string | conventional | yes | Name of the publishing outlet. |
| `language` | string | conventional | yes | BCP 47 language tag, e.g. `fr`, `de-CH`. |
| `main_point` | string | conventional | yes | The document's main point, as identified by the producer's analysis. |
| `monitoring_report_path` | string | conventional | yes | Path, relative to the bundle root and under `monitoring/`, of the latest processing monitoring report (HTML). |

### 5.2 Inferred actors (`actors`)

One row per reconciled actor. Primary key: `id`.

| Field | Type | Status | Null | Description |
| --- | --- | --- | --- | --- |
| `id` | string | required | no | Actor id, unique in the snapshot. |
| `canonical_name` | string | required | no | Canonical name of the actor. SHOULD be unique; homonyms trigger a warning. |

### 5.3 Inferred statements (`statements`)

One row per inferred statement. Primary key: `id`. Foreign keys: `source_document_id` → `source_documents.id`; `claim_id` → `claims.id`.

| Field | Type | Status | Null | Description |
| --- | --- | --- | --- | --- |
| `id` | string | required | no | Statement id, unique in the snapshot. |
| `source_document_id` | string | required | no | Document the statement was inferred from. |
| `claim_id` | string | required | yes | Claim the statement belongs to; null when the statement was set aside (section 2, rule 3). |
| `text` | string | required | no | The statement. |
| `inferred_at` | datetime | required | no | When the statement was inferred. |
| `inference_tool` | string | required | no | Name of the statement inference tool, e.g. `karaage`. |
| `inference_version` | string | required | no | Version of that tool. Statements from several versions may coexist in one snapshot. |
| `source_text_length` | integer | required | no | Length of the document text at inference time, in code points. Minimum 1. |
| `char_start` | integer | required | no | Start of the source excerpt, 0-based, inclusive. Minimum 0. |
| `char_end` | integer | required | no | End of the source excerpt, exclusive. `char_start < char_end ≤ source_text_length`. |
| `text_short` | string | conventional | yes | A shorter version of the statement. |
| `raw_actor_aliases` | array | conventional | yes | Non-empty JSON array of the names given to the speaker by statement inference, before reconciliation. For monitoring. |

### 5.4 Inferred claims (`claims`)

One row per inferred claim. Primary key: `id`. Foreign key: `actor_id` → `actors.id`.

| Field | Type | Status | Null | Description |
| --- | --- | --- | --- | --- |
| `id` | string | required | no | Claim id, unique in the snapshot. |
| `actor_id` | string | required | no | The actor making the claim. |
| `text` | string | required | no | The claim, restated as one text. |
| `inferred_at` | datetime | required | no | When the claim was inferred. |
| `inference_tool` | string | required | no | Name of the claim inference tool. |
| `inference_version` | string | required | no | Version of that tool. |

A claim's statements are the rows of `statements` whose `claim_id` equals its `id`; the list is not stored on the claim. Every claim MUST have at least one statement.

## 6. Field categories and documentation

Every field is either standard (defined by this specification) or flex (defined by the producer), and every field of either kind MUST be documented in the descriptor with a type and a non-empty description.

### 6.1 Standard fields

- Required fields MUST be declared with the name, type and constraints of section 5: `"constraints": {"required": true}` on every non-null field, plus the listed minimums and the datetime format of section 3.3.
- Conventional fields, when present, MUST be declared with the type and constraints of section 5. A producer that records one of these things MUST use the conventional name rather than a flex field.
- Descriptions of standard fields MAY be reworded, but SHOULD be copied from Appendix A.

### 6.2 Flex fields

A flex field is any further column the producer finds useful, e.g. `paywalled` on documents or `sentiment` on statements.

- It MUST have a Table Schema type, and SHOULD use the most specific one (`integer`, `number`, `boolean`, `datetime`, `array`) rather than `string`.
- Its `description` MUST say what the field holds and, where relevant, how it was computed and its unit.
- Its name SHOULD match `^[a-z][a-z0-9_]*$`.
- It may sit anywhere in the column order.
- It cannot collide with a standard field: field names are unique within a schema, so a column bearing a standard name *is* that standard field and is checked as such.
- Consumers MUST NOT fail on flex fields they do not know. A consumer that depends on a particular flex field agrees on it with the producer outside this specification and SHOULD check that the field is present.

Standard names are those of the bundle's declared `spec_version`. If a later minor version adds a conventional field `x`, a column `x` in an older bundle is still a flex field and keeps its documented meaning (section 8).

### 6.3 Corpus-level flex attributes

Attributes of the snapshot as a whole go in `snapshot.corpus_attributes` (section 4.2), each with a `name`, a `value` and a `description`.

### 6.4 Extra resources

A bundle MAY contain further tabular resources, for instance an `outlets` table. Each MUST follow the rules of sections 3 and 4.3, live under `data/`, and carry a name other than the four standard ones. A flex field of a standard table MAY reference an extra resource through a foreign key (e.g. `source_documents.outlet_id` → `outlets.id`). Consumers MUST ignore extra resources they do not know.

## 7. Validation

Each check yields either an **error**, which makes the bundle invalid, or a **warning**, which is reported but does not. Producers MUST NOT publish a bundle with errors and consumers MUST refuse one; both SHOULD run the same validator and show warnings to a human.

### 7.1 Errors

| Code | Raised when | Detected by |
| --- | --- | --- |
| `descriptor-invalid` | `datapackage.json` is missing, is not JSON, or is not a valid Data Package v2 descriptor. | frictionless |
| `spec-version-unsupported` | `snapshot.spec_version` is missing, is not `MAJOR.MINOR.PATCH`, or has a major version the validator does not support. | custom |
| `descriptor-property-missing` | A MUST property of section 4 is missing or malformed: `name` pattern, `created` format, `snapshot.producer`, an incomplete `corpus_attributes` entry. | custom |
| `resource-missing` | One of the four resources is not declared, is declared with another path, or its file is absent. | custom |
| `field-missing` | A required field of section 5 is not declared. | custom |
| `field-definition-mismatch` | A standard field (required or conventional) is declared with another type, format or constraints than section 5. | custom |
| `field-undocumented` | A field, standard or flex, has no non-empty `description`. | custom |
| `header-mismatch` | A CSV header differs from the declared field list (frictionless `incorrect-label`, `missing-label`, `extra-label`). | frictionless |
| `cell-invalid` | A value does not parse as its declared type or breaks a constraint: null in a non-null field, a timestamp not in UTC `Z` form, a negative offset (frictionless `type-error`, `constraint-error`). | frictionless |
| `duplicate-id` | An `id` appears twice in one resource (frictionless `primary-key`). | frictionless |
| `dangling-reference` | A foreign key points to no row (frictionless `foreign-key`). | frictionless |
| `claim-without-statements` | No statement references a claim. | custom |
| `offsets-out-of-range` | A statement breaks `char_start < char_end ≤ source_text_length`. | custom |
| `aliases-invalid` | `raw_actor_aliases` is not a non-empty array of non-empty strings. | custom |
| `monitoring-report-missing` | `monitoring_report_path` points outside `monitoring/` or to a file absent from the bundle. | custom |

### 7.2 Warnings

| Code | Raised when |
| --- | --- |
| `statement-unbundled` | Statements have a null `claim_id`. Reported once, with their count and ids. |
| `actor-without-claims` | No claim references an actor. |
| `source-text-changed` | A statement's `source_text_length` differs from the current length of its document's `text`; its excerpt location is approximate (section 9.1). |
| `published-at-missing` | `source_documents` has no `published_at` column, or some of its values are null. |
| `duplicate-origin` | Two documents share the same (`origin_system`, `origin_id`). |
| `duplicate-actor-name` | Two actors share the same `canonical_name`. |
| `flex-name-style` | A flex field or corpus attribute name does not match `^[a-z][a-z0-9_]*$`. |
| `inference-description-missing` | `snapshot.statement_inference.description` or `snapshot.claim_inference.description` is missing. |
| `spec-version-newer-minor` | The bundle declares a minor version newer than the validator knows; fields the validator does not know are treated as flex. |

### 7.3 Validator

The validator is a Python package that both producers and consumers depend on.

- Entry point: `validate(path) -> Report`, where `path` is a zip, a bundle folder or a `datapackage.json`.
- `Report` holds `valid` (true when there are no errors), `errors` and `warnings` (lists of issues) and `stats` (row counts per resource, number of unbundled statements, number of documents whose text changed).
- Each issue holds `code` (from the tables above), `message`, and where applicable `resource`, `field` and `row_ids` (truncated to the first 20).
- Command line: `snapshot-validate PATH [--json] [--strict]`. Exit code 0 when valid, 1 when there are errors, 2 when the path cannot be read. `--strict` turns warnings into errors, for producers' continuous integration.
- Implementation: run frictionless-py's `validate()` first (structure, types, constraints, keys) with its error limit raised so every error is reported, and map its error types to the codes above. Then run the custom checks with pandas. Custom checks on a resource MAY be skipped when frictionless found errors in it.
- Rules are applied as defined by the bundle's declared `spec_version` (section 8).

## 8. Versioning and compatibility

This specification is versioned `MAJOR.MINOR.PATCH`, and every bundle declares the version it conforms to in `snapshot.spec_version`; this is the field that guarantees producer–consumer compatibility.

| Change | Examples | Version bump |
| --- | --- | --- |
| Clarification, no change to what is valid | Rewording, a new example | PATCH |
| Backward-compatible addition | A new conventional field, a new warning, a new optional descriptor property | MINOR |
| Anything else | A new required field or error, a rename, a type change | MAJOR |

Rules:

1. Producers MUST write the version they implement.
2. Consumers MUST refuse a bundle whose major version they do not support.
3. A consumer built for version 1.y MAY read any 1.x bundle. When x > y, it treats fields it does not know as flex.
4. The validator applies the rules of the bundle's declared version, including its list of standard field names (section 6.2).

## 9. Implementation notes (informative)

This section is advice, not requirements.

### 9.1 Locating an excerpt after the text changed

When a document's current text length *L* differs from a statement's `source_text_length` *L₀*, a reviewing interface estimates the excerpt by scaling both offsets by the same ratio, clamped to the text:

```latex
\text{start}' = \operatorname{round}\!\left(\text{char\_start} \times \frac{L}{L_0}\right), \qquad \text{end}' = \operatorname{round}\!\left(\text{char\_end} \times \frac{L}{L_0}\right)
```

The result is a focus hint, not an exact span; widening it by a margin (a sentence or a few hundred characters) is sensible.

### 9.2 Reading a snapshot with pandas

```python
import json, zipfile
import pandas as pd

z = zipfile.ZipFile("swiss-dailies_20261029T101100Z.zip")
meta = json.load(z.open("datapackage.json"))
assert meta["snapshot"]["spec_version"].split(".")[0] == "1"

def read(file):
    return pd.read_csv(z.open(f"data/{file}.csv"), dtype=str,
                       keep_default_na=False, na_values=[""])

docs, actors, statements, claims = (read(f) for f in
    ["source_documents", "inferred_actors",
     "inferred_statements", "inferred_claims"])

# Each inferred statement with its claim's actor (NaN for set-aside statements)
st = statements.merge(claims[["id", "actor_id"]],
                      left_on="claim_id", right_on="id",
                      how="left", suffixes=("", "_claim"))
```

- `keep_default_na=False, na_values=[""]` makes only empty cells missing. Without it, pandas reads strings such as `NA`, `null` or `None` as missing, which corrupts names and texts.
- Reading everything as strings and casting afterwards keeps ids intact (`007` stays `007`). Cast offsets with `astype(int)`, timestamps with `pd.to_datetime(col, utc=True)`, and array columns with `json.loads`.
- To get typed values directly, frictionless-py works too: `Package(path).get_resource("statements").read_rows()` returns Python datetimes, integers and lists.

### 9.3 Writing a snapshot

- Write CSVs with `csv.writer(fh, lineterminator="\n")` on files opened with `newline=""` and `encoding="utf-8"`; serialise arrays with `json.dumps(value, ensure_ascii=False)`.
- Start the descriptor from Appendix A, add the conventional and flex fields the bundle carries, and keep field order identical to the CSV header.
- Zip the folder's contents, not the folder, so `datapackage.json` sits at the archive root.
- Run the validator in `--strict` mode before publishing.

### 9.4 Frictionless version

frictionless-py 5.21 validates conforming bundles both as a folder and as a zip, keeps the custom `snapshot` property, and reports dangling foreign keys, duplicate ids, nulls in required fields, malformed arrays and non-`Z` timestamps. Pin `frictionless>=5.18,<6`.

## 10. Out of scope

Topics deliberately left out of 1.0:

- **Comparing snapshots.** Ids carry no meaning across snapshots. The only reliable cross-snapshot key is (`origin_system`, `origin_id`) for source documents; statements, claims and actors cannot be matched between two snapshots, and consumers that update from a newer snapshot regenerate their derived data. A later version could let producers declare stable ids per resource, with rules for when an id must change.
- **Monitoring actor reconciliation.** Raw aliases are kept on statements, but how they map to actors is not recorded.

## Appendix A. Example descriptor

A complete `datapackage.json` for a bundle that carries every standard field, one flex field (`paywalled`) and one corpus attribute, with `published_at` declared at day precision. It validates with frictionless-py 5.21. Producers can start from it and delete the conventional fields they do not use.

```json
{
  "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
  "name": "swiss-dailies",
  "title": "Swiss daily newspapers",
  "created": "2026-10-29T10:11:00Z",
  "snapshot": {
    "spec_version": "1.0.0",
    "producer": {"name": "snapshot-builder", "version": "0.4.2"},
    "statement_inference": {"description": "Statements extracted from each document by Karaage; see its release notes for the model per version."},
    "claim_inference": {"description": "Statements by the same reconciled actor grouped when semantically similar and published within 7 days of each other. Aliases reconciled by name clustering and manual review."},
    "corpus_attributes": [
      {"name": "country", "value": "CH", "description": "Country of the outlets (ISO 3166-1 alpha-2)."}
    ]
  },
  "resources": [
    {
      "name": "source_documents",
      "type": "table",
      "path": "data/source_documents.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Document id, unique in the snapshot."},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "Full text of the document; reference for statement offsets."},
          {"name": "origin_system", "type": "string", "constraints": {"required": true}, "description": "System the document was obtained from, e.g. newsapi."},
          {"name": "origin_id", "type": "string", "constraints": {"required": true}, "description": "Id of the document in origin_system."},
          {"name": "type", "type": "string", "constraints": {"required": true}, "description": "Kind of document, e.g. article."},
          {"name": "updated_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "Last time this document was created or modified in the corpus (UTC)."},
          {"name": "published_at", "type": "date", "description": "Publication date (day precision)."},
          {"name": "title", "type": "string", "description": "Headline or title."},
          {"name": "url", "type": "string", "format": "uri", "description": "Public URL of the document."},
          {"name": "outlet", "type": "string", "description": "Name of the publishing outlet."},
          {"name": "language", "type": "string", "description": "BCP 47 language tag."},
          {"name": "main_point", "type": "string", "description": "The document's main point, as identified by the producer's analysis."},
          {"name": "monitoring_report_path", "type": "string", "description": "Relative path, under monitoring/, of the latest processing monitoring report."},
          {"name": "paywalled", "type": "boolean", "description": "Flex: true when the article was behind a paywall at collection time."}
        ],
        "primaryKey": ["id"]
      }
    },
    {
      "name": "actors",
      "type": "table",
      "path": "data/inferred_actors.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Actor id, unique in the snapshot."},
          {"name": "canonical_name", "type": "string", "constraints": {"required": true}, "description": "Canonical name of the actor."}
        ],
        "primaryKey": ["id"]
      }
    },
    {
      "name": "statements",
      "type": "table",
      "path": "data/inferred_statements.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Statement id, unique in the snapshot."},
          {"name": "source_document_id", "type": "string", "constraints": {"required": true}, "description": "Document the statement was inferred from."},
          {"name": "claim_id", "type": "string", "description": "Claim the statement belongs to; null when set aside."},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "The statement."},
          {"name": "inferred_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "When the statement was inferred (UTC)."},
          {"name": "inference_tool", "type": "string", "constraints": {"required": true}, "description": "Name of the statement inference tool."},
          {"name": "inference_version", "type": "string", "constraints": {"required": true}, "description": "Version of the statement inference tool."},
          {"name": "source_text_length", "type": "integer", "constraints": {"required": true, "minimum": 1}, "description": "Length of the document text at inference time, in code points."},
          {"name": "char_start", "type": "integer", "constraints": {"required": true, "minimum": 0}, "description": "Start of the source excerpt, 0-based, inclusive, in code points."},
          {"name": "char_end", "type": "integer", "constraints": {"required": true, "minimum": 1}, "description": "End of the source excerpt, exclusive, in code points."},
          {"name": "text_short", "type": "string", "description": "A shorter version of the statement."},
          {"name": "raw_actor_aliases", "type": "array", "description": "Names given to the speaker by statement inference, before reconciliation (JSON array)."}
        ],
        "primaryKey": ["id"],
        "foreignKeys": [{"fields": ["source_document_id"], "reference": {"resource": "source_documents", "fields": ["id"]}}, {"fields": ["claim_id"], "reference": {"resource": "claims", "fields": ["id"]}}]
      }
    },
    {
      "name": "claims",
      "type": "table",
      "path": "data/inferred_claims.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Claim id, unique in the snapshot."},
          {"name": "actor_id", "type": "string", "constraints": {"required": true}, "description": "The actor making the claim."},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "The claim, restated as one text."},
          {"name": "inferred_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "When the claim was inferred (UTC)."},
          {"name": "inference_tool", "type": "string", "constraints": {"required": true}, "description": "Name of the claim inference tool."},
          {"name": "inference_version", "type": "string", "constraints": {"required": true}, "description": "Version of the claim inference tool."}
        ],
        "primaryKey": ["id"],
        "foreignKeys": [{"fields": ["actor_id"], "reference": {"resource": "actors", "fields": ["id"]}}]
      }
    }
  ]
}
```
