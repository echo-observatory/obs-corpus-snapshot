# Observatory Corpus Snapshot Specification 2.1

Version 2.1.0 · 20 December 2026 · Status: final. The changes from 2.0.0 are listed in Appendix B.

## 1. Purpose and scope

A **snapshot** is a self-contained, archivable bundle holding a corpus of source documents and everything inferred from them (inferred actors, inferred statements and inferred claims) at one point in time. This specification fixes its format so that any conforming producer's output can be read by any conforming consumer, with the spec version as the only coordination needed between them.

In scope:

- the file layout and serialisation of a snapshot;
- the four mandatory resources and their standard fields, and the optional conventional resources;
- how producers add and document extra information (flex fields);
- the validation rules shared by producers and consumers;
- versioning of this specification.

Out of scope (see section 10): comparing snapshots (id stability), monitoring of actor reconciliation, and the inference methods themselves. The specification is deliberately neutral about which tools perform inference; tool names appear only as data.

The key words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. A **producer** is software that writes snapshots, a **consumer** is software that reads them, and the **reference validator** is the implementation of section 7 that both run (section 7.3).

## 2. Concepts

Inferred statements are extracted from source documents and grouped into inferred claims; each inferred claim is attributed to exactly one inferred actor.

```mermaid
erDiagram
    source_documents ||--o{ inferred_statements : "source_document_id"
    inferred_claims |o--|{ inferred_statements : "claim_id"
    inferred_actors ||--o{ inferred_claims : "actor_id"
```

*Data model: four resources and three foreign keys (section 5).* Each statement points to one document and at most one claim; a statement's actor is reached only through its claim.

| Term | Definition |
| --- | --- |
| Corpus | A named, evolving collection of source documents for one case, identified by a slug (e.g. `swiss-dailies`). |
| Snapshot | The corpus and everything inferred from it at one moment. Identified by the pair (corpus slug, creation timestamp). Always complete, never a delta. |
| Source document | A text as ingested (article, post, …), with its full text and a reference to the system it came from. |
| Inferred statement | A short English statement inferred from one excerpt of one source document by the statement inference process. *Statement* for short. |
| Raw actor alias | A name for the speaker of an inferred statement as output by statement inference, before reconciliation. |
| Inferred claim | One or more similar inferred statements by the same inferred actor over a short period, restated as one English text by the claim inference process. *Claim* for short. |
| Inferred actor | The reconciled speaker of an inferred claim (a person or an organisation), produced by claim inference. *Actor* for short. |
| Statement inference | The process that turns source documents into inferred statements. |
| Claim inference | The process that turns inferred statements into inferred claims and inferred actors, including actor reconciliation. |

Attribution rules:

1. Actor attribution lives on claims only. The actor of a statement is the actor of its claim.
2. A statement belongs to at most one claim, and normally to exactly one. Single-statement claims are expected and common.
3. A statement in no claim either was set aside by claim inference, which kept it out of every claim, or belongs to a claim that was left out of the bundle (rejected, for instance for staying too close to its source). Its `claim_status` says which. It is kept for monitoring and has no actor.
4. A claim may group statements from several source documents.
5. How claim inference groups statements (time window, similarity, reconciliation) is up to the producer and is described in prose in the descriptor (section 4).

Language: statements and claims MUST be written in English (their `text`, and a claim's `text_short`), whatever the language of their source documents. The language of a source document is recorded in `source_documents.language` (section 5.1).

## 3. Bundle format

A snapshot is a [Frictionless Data Package v2](https://datapackage.org/standard/data-package/): a `datapackage.json` descriptor plus a UTF-8 CSV file per resource (the four standard ones, and any conventional or extra resource), distributed as one zip or as the equivalent folder (section 3.1).

### 3.1 Layout

```
datapackage.json
data/source_documents.csv
data/inferred_actors.csv
data/inferred_statements.csv
data/inferred_claims.csv
data/claim_map.csv     optional: a conventional resource (section 5.5)
reports/               optional: what a person reads (section 4.4)
  index.html
```

- The descriptor and the four CSV paths above are fixed (MUST), so a consumer can read the tables without parsing the descriptor. Each standard table's file is named after its resource (section 5).
- Reports, logs and any other file meant for a person go under `reports/`, which section 4.4 describes.
- The bundle is distributed as a zip with `datapackage.json` at the archive root, not inside an enclosing folder. The unpacked folder is an equally valid form.
- Recommended file name: `<corpus slug>_<created as YYYYMMDDTHHMMSSZ>.zip`, e.g. `swiss-dailies_20261029T101100Z.zip`; for a bundle with revisions (section 4.5), `<corpus slug>_<created>_r<N>.zip`, where N is its last revision, e.g. `swiss-dailies_20261029T101100Z_r1.zip`.
- The bundle MAY contain other files (a README, for instance). Consumers MUST ignore files they do not know.

### 3.2 CSV dialect

- Files MUST be UTF-8 without a byte order mark.
- Files follow [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180) except for the line terminator: comma delimiter, `"` as quote character, quotes doubled inside quoted fields, any field containing a comma, quote or line break quoted, and `\n` (not RFC 4180's `\r\n`) at the end of every record. Python's `csv.writer(fh, lineterminator="\n")` on a file opened with `newline=""` produces exactly this. A file whose records end with `\r\n` is invalid.
- The first row is the header. Its column names and order MUST equal the field list declared for that resource in the descriptor.
- An empty cell is a null. A string field therefore cannot hold an empty string; producers write null for "no value".
- The descriptor MUST NOT alter this representation: resources declare no `dialect`, schemas declare neither `missingValues` nor `fieldsMatch`, and fields declare none of `missingValues`, `trueValues`, `falseValues`, `decimalChar`, `groupChar` and `bareNumber`. frictionless-py honours these options, so it would otherwise accept a semicolon delimiter, a reordered header, or `NA` read as a null.

### 3.3 Value conventions

- **Ids** are non-empty strings, unique within their resource. Any scheme works (integers written as strings, UUIDs, reused external ids). In this version an id has no meaning outside its snapshot (section 10).
- **Timestamps** are UTC, written exactly `YYYY-MM-DDTHH:MM:SSZ` (e.g. `2026-10-29T10:11:00Z`): every component zero-padded, a literal `T` and `Z`, no offset and no fractional seconds. Every `datetime` field, standard or flex, MUST declare `"format": "%Y-%m-%dT%H:%M:%SZ"`. With this format frictionless-py rejects offsets, a missing `Z` and fractional seconds, but it parses with `strptime`, which also accepts unpadded or space-padded components (`2026-1-9T1:2:3Z`); the validator therefore checks the exact form itself.
- **Dates** (day precision) are written exactly `YYYY-MM-DD` (e.g. `2026-10-29`). Every `date` field, standard or flex, MUST use Table Schema's default date format: it declares no `format`, or `"format": "default"`. The validator checks the exact form, for the same reason as timestamps. The standard date fields are `published_at` when declared at day precision (section 5.1), and `start_date` and `end_date` (section 5.4).
- **Lists** use the `array` type: a JSON array in the cell, e.g. `["The minister", "Jane Doe"]`, CSV-quoted.
- **Booleans** are written `true` or `false`, in lowercase. frictionless-py also accepts `True`, `TRUE`, `1`, `0` and other spellings, so the validator checks the exact spelling itself.

### 3.4 Text and character offsets

A statement points into its source document with `char_start` and `char_end`:

- Offsets count **Unicode code points**, i.e. Python `str` indices. Not bytes, and not UTF-16 code units: JavaScript and Java string indices differ from Python's on characters outside the Basic Multilingual Plane, such as emoji.
- Offsets are 0-based and end-exclusive: the excerpt is `text[char_start:char_end]`.
- `source_text_length` is the length, in the same unit, of the document text the statement was inferred from.
- Producers SHOULD normalise document text before statement inference (Unicode NFC, `\n` line endings), so that later rewrites of the file do not shift offsets.
- If a document's text changes after inference (shortened, cleaned, summarised), its statements keep their original offsets and `source_text_length`. Offsets are then approximate, and consumers locate the excerpt by rescaling (section 9.1).

## 4. Descriptor

`datapackage.json` carries the snapshot's identity, its provenance and the definition of every field. It MUST be self-contained: schemas are written inline as objects, never referenced by URL or path, so a bundle validates offline.

### 4.1 Standard Data Package properties

| Property | Status | Content |
| --- | --- | --- |
| `$schema` | MUST | `https://datapackage.org/profiles/2.0/datapackage.json` |
| `name` | MUST | Corpus slug, matching `^[a-z0-9][a-z0-9._-]*$`. Identical for all snapshots of one corpus. |
| `created` | MUST | Snapshot creation timestamp, format of section 3.3. |
| `resources` | MUST | The four standard resources of section 5, plus any conventional resources (section 5.5) and extra resources (section 6.4). |
| `title` | SHOULD | Human-readable corpus name. |
| `description` | MAY | Free text about the corpus. |

Other Data Package properties (`licenses`, `sources`, `contributors`, `keywords`, …) MAY be used with their standard meaning.

### 4.2 The `snapshot` object

Everything specific to this specification sits under one custom top-level property, `snapshot`.

| Property | Status | Content |
| --- | --- | --- |
| `spec_version` | MUST | Version of this specification the bundle conforms to, e.g. `"2.1.0"` (section 8). |
| `producer.name` | MUST | Name of the software that assembled the bundle. |
| `producer.version` | MUST | Its version. |
| `statement_inference.description` | SHOULD | Prose: how statements were inferred (tool, model, settings). |
| `claim_inference.description` | SHOULD | Prose: how statements were grouped into claims (time window, similarity), how actors were reconciled, and, when claims carry `start_date` and `end_date`, how those dates were determined. |
| `corpus_attributes` | MAY | List of corpus-level flex attributes, each an object with `name`, `value` and `description`. |
| `reports` | MAY | List of the reports under `reports/`, with where each shows the items of the tables (section 4.4). |
| `revisions` | MAY | Ordered list of the revisions made to the bundle after it was created (section 4.5). |
| `files` | MAY | The sharing labels of the files outside the data tables (section 4.6). |

`statement_inference` and `claim_inference` MAY carry further keys (parameters, model names); consumers MUST NOT rely on them. In `corpus_attributes`, `name` MUST match `^[a-z][a-z0-9_]*$` and be unique in the list, `value` is any JSON value, and `description` MUST be a non-empty string. An attribute SHOULD carry a `sharing` label (section 4.6), and MAY carry a `purpose` (section 4.7).

The `snapshot` object MUST NOT carry properties other than those of the table above, so that later minor versions can add properties without colliding with producers' own. Producer-specific information goes in `corpus_attributes`, or under `statement_inference` and `claim_inference` for details of the inference. Consumers MUST ignore `snapshot` properties they do not know, which may come from a later minor version (section 8).

### 4.3 Resource objects

Each resource MUST declare `name`, `"type": "table"`, `path`, `"format": "csv"`, `"mediatype": "text/csv"`, `"encoding": "utf-8"` and an inline `schema`, and MUST NOT declare a `dialect` (section 3.2). It SHOULD declare a non-empty `description`: what one row is, and how it relates to the other tables. Appendix A gives one for each resource of section 5.

The schema of each standard resource, and of each conventional resource the bundle carries, MUST declare the primary key and foreign keys given in section 5. frictionless-py checks uniqueness and references only for the keys a schema declares, so without them duplicate ids and dangling references would go unnoticed. Further foreign keys MAY be declared on flex fields (section 6.4).

Each field in a schema MUST declare `name`, `type` and a non-empty `description`. It SHOULD declare a `sharing` label (section 4.6), and MAY declare a `purpose` (section 4.7). It MAY declare `title`, `format`, `constraints`, `example` and other Table Schema field properties, except the representation options forbidden by section 3.2. Appendix A shows a complete descriptor.

Descriptions are read by people and by software, such as an AI agent through a server that exposes the bundle. They are written for a reader who knows nothing of the producer: what the value is, its unit, what a null means, and which other field it relates to.

### 4.4 Reports

A bundle MAY carry reports: pages that explain how it was made and let a person follow any item through the steps that made it. They sit under one folder, `reports/`, and `snapshot.reports` lists them.

**Folder.** `reports/index.html` MUST exist when `snapshot.reports` lists any report, and SHOULD link to every report it lists: it is the page to open first. Beyond that, the layout is a convention (SHOULD): `reports/` holds `index.html` and one subfolder per step that wrote reports, each with its entry page as its `index.html` (`reports/claims/index.html`), and files of no step go in `reports/misc/`. A report's own files (subpages, stylesheets, machine-readable companions) stay in its folder.

**List.** `snapshot.reports` is a list of objects, in the order the reports were added:

| Key | Status | Content |
| --- | --- | --- |
| `path` | MUST | A file under `reports/`: relative to the bundle root, with `/` separators, starting with `reports/`, and with no empty, `.` or `..` segments. |
| `step` | MUST | Non-empty prose: the step that wrote the report, e.g. `Infer claims`. |
| `description` | MUST | Non-empty prose: what the report holds. |
| `mediatype` | MUST | Its media type, e.g. `text/html`, `application/json`. |
| `links` | MAY | Where the report shows the rows of each resource: an object from a resource name to a link template. |

Entries MAY carry further keys; consumers MUST NOT rely on them.

**Link templates.** A template is a relative URL from the bundle root, with placeholders `{field}` that name fields of its resource: `"inferred_claims": "reports/claims/actors/{actor_id}.html#{id}"`. The braces `{` and `}` appear only in placeholders.

- **Expanding** a template for a row puts the row's value in place of each placeholder, as written in the CSV file, encoded in UTF-8 and percent-encoded: every character but the unreserved ones of [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986) (`A`–`Z`, `a`–`z`, `0`–`9`, `-`, `.`, `_`, `~`) is encoded. A row with a null value for any placeholder has no link.
- **A row whose link leads to no file** of the bundle has no link either: a report need not show every row of the resource it links (a translation report has pages for translated documents only, for instance). It is not an error. Consumers check that the file exists before showing the link.
- **The result** is a URL reference relative to the bundle root, usable as it is as an href from a page at the root. Its part before any `#`, percent-decoded, is the path of a file in the bundle, under `reports/`, with the path rules of `path`; the part after `#`, if any, is a fragment that names an element of that file.
- A template MUST NOT carry a scheme, a query (`?`) or a backslash.
- Several reports may link the same resource: each shows its rows in its own way (a document's score in one, its translation in another).

Example: a report of claim inference with a page per actor, which anchors each claim by its id.

```json
"reports": [
  {"path": "reports/claims/index.html", "step": "Infer claims", "mediatype": "text/html",
   "description": "How the claims were made, with a page per actor.",
   "links": {"inferred_actors": "reports/claims/actors/{id}.html",
             "inferred_claims": "reports/claims/actors/{actor_id}.html#{id}"}}
]
```

The reference validator checks that every listed report exists, that every template names a declared resource and its fields, and that every row's link is a path under `reports/` with the path rules of `path`. It does not check that the file exists, since a row whose link leads to none has no link, nor fragments. Its report counts, for each template, the rows that have a value for every placeholder and those whose link leads to a file (`stats.report_links`, section 7.3).

### 4.5 Revisions

A snapshot keeps being worked on after its producer writes it: a map is added, enrichments come on top of the claims, a person corrects actor reconciliation. Each such change is a **revision**, recorded in `snapshot.revisions`. A revision keeps the snapshot's identity and its ids. It is either:

- **additive:** it adds a resource, a field or a report and changes no existing cell (a map, an enrichment);
- **corrective:** it adds, changes or removes rows or cells of any resource (a manual reconciliation).

Running statement or claim inference again, for new documents or with a new tool version, makes a new snapshot with a new `created`, not a revision. Resuming a crashed producer run is not a revision either: the run still yields one bundle, and the producer's own report records the resume.

**List.** `snapshot.revisions` is a list of objects in the order the revisions were made. Software that revises a bundle appends its entry, and never rewrites earlier ones. `producer` and `created` keep describing the creation of the snapshot, which counts as revision 0.

| Key | Status | Content |
| --- | --- | --- |
| `revision` | MUST | Integer: 1, 2, … in list order, with no gaps. |
| `at` | MUST | When the revision was made, in the timestamp format of section 3.3; not earlier than `created`, nor than the previous revision's `at`. |
| `tool` | MUST | An object: `name`, the software that made the revision, and `version`, its version. A hand edit uses `{"name": "manual"}`, with no version. |
| `description` | MUST | Non-empty prose: what was added or changed, and why. |
| `writes` | MUST | Non-empty list of what the revision added, changed or removed. |
| `reads` | MUST | List, possibly empty, of what it was computed from. |

Entries MAY carry further keys, such as the settings of the tool; consumers MUST NOT rely on them.

**Items.** An item of `writes` or `reads` is one of:

- a resource name (`claim_map`), which covers all its fields;
- a field, written `resource.field` (`inferred_claims.text`);
- a path under `reports/`, with the path rules of section 4.4: a file, or a folder ending with `/` (`reports/map/`), which covers everything in it.

Two items overlap when they are equal, when one is a resource and the other one of its fields, or when one is a folder and the other a path in it. Items are names, not checked against the declared resources: a corrective revision may remove what it names.

**Identity.** The slug and `created` still name the snapshot; the number of its last revision names one version of it, as in the recommended file name (section 3.1). Within one snapshot, an id never names a different row in a later revision; a corrective revision may remove ids or add new ones.

**Stale layers.** A revision computed from content that a later revision changed may be out of date. Revision *i* is **stale** when a later revision *j* writes an item that overlaps one *i* read, and neither *j* nor a revision after it writes again everything *i* wrote. An item is written again by an equal item, by its resource, or by a folder that holds it. The validator warns about it (`layer-stale`); it does not check that entries are truthful, so a change nobody records goes unnoticed.

Example: a map, then a manual merge of two actors.

```json
"revisions": [
  {"revision": 1, "at": "2026-12-18T09:00:00Z", "tool": {"name": "docs-to-map", "version": "1.1.0"},
   "description": "Added claim_map: positions and clusters of the claims.",
   "reads": ["inferred_claims.id", "inferred_claims.text"], "writes": ["claim_map", "reports/map/"], "settings": {}},
  {"revision": 2, "at": "2026-12-19T14:30:00Z", "tool": {"name": "manual"},
   "description": "Merged actor a-12 into a-7 (same minister, two spellings).",
   "reads": [], "writes": ["inferred_actors", "inferred_claims.actor_id"]}
]
```

The map is not stale: revision 2 changes nothing it read. Had revision 2 changed `inferred_claims.text`, revision 1 would be stale until a later revision wrote `claim_map` and `reports/map/` again.

### 4.6 Sharing

A snapshot holds content that may not leave the team that made it, for legal and ethical reasons (the text of the sources, and what reproduces it), next to metadata and inferred texts that may be published. Labels say which is which, so that no consumer has to guess.

**Principle.** As open as possible, as closed as necessary, following the FAIR principles. Bibliographic metadata (titles, outlets, URLs, dates, ids) is public: it is how a source is found and cited. Content that reproduces a restricted source, or is derived from one, stays restricted, unless the process that made it moved it away from the source: a translation of a restricted text is restricted; claims that claim inference checked, or made, distant from the source's wording may be public though the statements are not. A claim needs distance from the source, not from its statements: the statements are a means to the claims. Titles SHOULD be public whatever the label of the source's text, `original_title` included: they are how a reader finds the article and goes back to its publisher.

**Labels.** A label is one of two values:

- `public`: may leave the data boundary;
- `restricted`: stays inside it.

Labels are per field, attribute or file; there are no labels per row. The software that writes something into the bundle labels it, from the labels of what it was computed from and the settings of the process that computed it.

**What carries a label:**

- **Every field,** standard and flex alike, SHOULD carry the property `sharing`. An extra or conventional resource MAY carry `sharing` as the label of its fields as a whole; a field's own label takes precedence. A standard resource MUST NOT carry one: its fields are labelled one by one.
- **Every corpus attribute** SHOULD carry a `sharing` key.
- **Every file outside the data tables** SHOULD be labelled by `snapshot.files`: a list of objects with a `path`, a file or a folder ending with `/`, with the path rules of section 4.4 but not limited to `reports/`, and a `sharing` label, and optionally a `description` of what the file or folder holds. The longest `path` that matches a file applies: the file itself, or the deepest folder that holds it. `datapackage.json` and the data tables take no label here: the descriptor is public (below), and a table's cells take their field's label. Files and folders whose name starts with `.` (system files such as `.DS_Store`) and the folder `__MACOSX/` are not counted.
- **Reports** hold full documents: `reports/` is labelled `restricted`, unless nothing in the bundle is.

Anything unlabelled counts as `restricted`, and the validator warns about it (`sharing-undeclared`).

**The rest of the descriptor is public:** `name`, `title`, `description`, the prose of `snapshot` (inference descriptions, report descriptions, revisions) and the fields' descriptions. Producers MUST NOT put restricted content in it.

**Rule for consumers.** Anything that leaves the data boundary carries only public values: a published page, a public release, data sent to an external service or AI app. A copy with only public values is not a snapshot, because `text` is required: consumers filter what they output, and this specification defines no redacted bundle.

**Labels state intent; they don't guarantee anything.** A claim rewritten away from its source can still come close to its wording.

**Precedence, for software that reads labels.** A field: its own `sharing`, else its extra or conventional resource's, else `restricted`. An attribute: its `sharing`, else `restricted`. A file: the entry of `snapshot.files` with the longest matching `path`, else `restricted`. The reference validator's helper `sharing()` applies these rules (section 7.3).

**Guidance (informative): usual labels when the source text is restricted.**

| Content | Label | Why |
| --- | --- | --- |
| `source_documents.text` and `original_text` | restricted | The source's words, or a translation of them. |
| `title`, `original_title`, `outlet`, `author`, `author_source`, `license`, `url`, `published_at`, `origin_system`, `origin_id`, `language`, `type`, `updated_at`, ids | public | Bibliographic metadata: how a source is found and cited. |
| `main_point` | restricted, unless its process keeps it away from the source's wording | A model's sentence about the text, not checked against its wording. |
| Statements' `text` | public if statement inference keeps it away from the source's wording, otherwise restricted | Depends on the process. |
| Claims' `text`, `text_short` and `context` | the label of the statements they come from, unless claim inference checks them, or makes them, distant from the source's wording | Depends on the process. The three complement each other, so one rule covers them. |
| Offsets, `source_text_length`, `raw_actor_aliases`, `inference_*`, actors | public | Positions, names and provenance. |
| `translation_status`, `inference_status`, `original_language`, `articulation`, `topic_anchor` | public | Statuses and categories. |
| `claim_map` | public | Positions, dot sizes and cluster numbers hold no text. |
| `reports/` | restricted | Reports quote full documents. |

When the source text is public, everything can be public, statements and claims included, whatever the process: unparaphrased statements, or claims written with paraphrasing off, for instance.

### 4.7 Purpose

A field is in a bundle either to be analysed or to retrace how the bundle was made. A consumer that offers the fields to an analyst (a map, a query tool, a server exposing the bundle to an AI agent) offers the first kind by default: the second is noise to a typical audience, and stays available on request. The property `purpose` says which is which.

**Values.**

- `analysis`: an element to analyse;
- `method`: there to retrace how the bundle was made (ids, versions, offsets, statuses). Consumers SHOULD offer it on request rather than by default.

**What carries it:**

- **Standard fields**, those of conventional resources included, have the purpose given in the Purpose column of section 5. A descriptor MAY repeat it on the field, and then MUST give the same value.
- **Flex fields** MAY carry `purpose`.
- **An extra or conventional resource** MAY carry `purpose` for its fields as a whole; a field's own takes precedence, and the fields section 5 defines keep theirs. A standard resource MUST NOT carry one: its fields have theirs.
- **A corpus attribute** MAY carry a `purpose` key.

Anything without one is `analysis`, so a producer marks only what is there for the method.

**Purpose is advisory.** It hides nothing and gates nothing: sharing labels (section 4.6) stay the only boundary, and a `method` field is still read when needed, an id to join tables for instance.

**Precedence, for software that reads it.** A field section 5 defines: its purpose there. Another field: its own `purpose`, else its extra or conventional resource's, else `analysis`. A corpus attribute: its `purpose`, else `analysis`. The reference validator's helper `purpose()` applies these rules (section 7.3).

## 5. Resources

A snapshot has exactly four required resources, and MAY carry the conventional resources of section 5.5. Each is stored in a fixed file named after the resource, `data/<resource name>.csv`:

| Resource name | File | One row per |
| --- | --- | --- |
| `source_documents` | `data/source_documents.csv` | source document |
| `inferred_actors` | `data/inferred_actors.csv` | inferred actor |
| `inferred_statements` | `data/inferred_statements.csv` | inferred statement |
| `inferred_claims` | `data/inferred_claims.csv` | inferred claim |
| `claim_map` (conventional) | `data/claim_map.csv` | inferred claim on the map |

Foreign keys and descriptor entries use the resource names. In the field tables below, **Status** *required* means the column MUST be present; *conventional* means the column MAY be present and, if it is, MUST have this name, type and meaning. **Null** says whether a cell may be empty. **Purpose** is the field's purpose (section 4.7). Constraints named in a description (minimum, `enum`) are part of the field's definition (section 6.1). Every table may also carry flex fields (section 6).

### 5.1 Source documents (`source_documents`)

One row per source document. Primary key: `id`.

| Field | Type | Status | Null | Purpose | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | string | required | no | method | Document id, unique in the snapshot. |
| `text` | string | required | no | analysis | Full text of the document, the reference for statement offsets (section 3.4). |
| `origin_system` | string | required | no | method | System the document was obtained from (an API, a scraper, an archive), e.g. `newsapi`. One spelling per system. |
| `origin_id` | string | required | no | method | Id of the document in `origin_system`. The pair (`origin_system`, `origin_id`) SHOULD be unique. |
| `type` | string | required | no | analysis | Kind of document. Open list; known value: `article`. New values SHOULD be lowercase snake\_case, e.g. `social_media_post`. |
| `updated_at` | datetime | required | no | method | Last time the document was created or modified in the corpus. |
| `published_at` | datetime or date | conventional | yes | analysis | Publication time. Declared either as `datetime` (timestamp format of section 3.3) or, when only the day is known, as `date` (date format of section 3.3). One type for the whole column; consumers read the declared type. |
| `title` | string | conventional | yes | analysis | Headline or title. |
| `url` | string, `format: uri` | conventional | yes | analysis | Public URL of the document. |
| `outlet` | string | conventional | yes | analysis | Name of the publishing outlet. |
| `author` | string | conventional | yes | analysis | The document's author or byline, as given: several names stay in one string, as written. Null when unknown; it may be known for some documents only. |
| `author_source` | string | conventional | yes | method | How `author` was found. Open list, like `type`; known values: `metadata`, given by the system the document came from; `text`, inferred from the document's text; `manual`, entered by a person. New values SHOULD be lowercase snake\_case. SHOULD be null when `author` is. |
| `license` | string | conventional | yes | analysis | The document's licence, as given, e.g. `CC BY 4.0`. Informative: not checked against a list. |
| `language` | string | conventional | yes | analysis | BCP 47 language tag of the document, e.g. `fr`, `de-CH`. Its statements and claims are in English regardless (section 2). |
| `main_point` | string | conventional | yes | analysis | The document's main point, as identified by the producer's analysis. |
| `translation_status` | string | conventional | yes | method | How translation went, when the document was given to it (constraint `"enum": ["translated", "passed-on", "failed"]`): `translated`, `text` and `title` are English translations of `original_text` and `original_title`; `passed-on`, the document was not in a language translation handles, and kept as it was; `failed`, translation failed, and the document SHOULD have `inference_status` `failed`. Null when the document was not given to translation. |
| `original_text` | string | conventional | yes | analysis | The source text of a translated document, before translation; null otherwise. |
| `original_title` | string | conventional | yes | analysis | The source title of a translated document; null otherwise. |
| `original_language` | string | conventional | yes | analysis | BCP 47 language tag of a translated document's source; null otherwise. `language` is then the language of `text`. |
| `inference_status` | string | conventional | yes | method | How statement inference went on the document (constraint `"enum": ["ok", "partial", "failed"]`): `ok`, in full, without error; `partial`, parts of it failed, and statements may be missing; `failed`, it failed as a whole, and the document has no statements. |

### 5.2 Inferred actors (`inferred_actors`)

One row per reconciled actor. Primary key: `id`.

| Field | Type | Status | Null | Purpose | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | string | required | no | method | Actor id, unique in the snapshot. |
| `canonical_name` | string | required | no | analysis | Canonical name of the actor. SHOULD be unique; homonyms trigger a warning. |
| `kind` | string | conventional | yes | analysis | Kind of actor: `person` or `organisation` (constraint `"enum": ["person", "organisation"]`). Null when unknown. |

### 5.3 Inferred statements (`inferred_statements`)

One row per inferred statement. Primary key: `id`. Foreign keys: `source_document_id` → `source_documents.id`; `claim_id` → `inferred_claims.id`.

| Field | Type | Status | Null | Purpose | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | string | required | no | method | Statement id, unique in the snapshot. |
| `source_document_id` | string | required | no | method | Document the statement was inferred from. |
| `claim_id` | string | required | yes | method | Claim the statement belongs to; null when it is in no claim (section 2, rule 3). |
| `claim_status` | string | required | no | method | Whether the statement is in a claim (constraint `"enum": ["claimed", "set-aside", "claim-rejected"]`): `claimed`, in the claim of `claim_id`; `set-aside`, kept out of every claim by claim inference; `claim-rejected`, in a claim that was left out of the bundle. `claim_id` is set exactly when the status is `claimed`. |
| `text` | string | required | no | analysis | The statement, in English. |
| `inferred_at` | datetime | required | no | method | When the statement was inferred. |
| `inference_tool` | string | required | no | method | Name of the statement inference tool, e.g. `karaage`. |
| `inference_version` | string | required | no | method | Version of that tool. Statements from several versions may coexist in one snapshot. |
| `source_text_length` | integer | required | no | method | Length of the document text at inference time, in code points. Minimum 1. |
| `char_start` | integer | required | no | method | Start of the source excerpt, 0-based, inclusive. Minimum 0. |
| `char_end` | integer | required | no | method | End of the source excerpt, exclusive. Minimum 1. `char_start < char_end ≤ source_text_length`. |
| `raw_actor_aliases` | array | conventional | yes | method | Non-empty JSON array of the names given to the speaker by statement inference, before reconciliation. For monitoring. |
| `articulation` | string | conventional | yes | analysis | How the statement connects to the corpus's topic anchor, the corpus attribute `topic_anchor` (constraint `"enum": ["explicit", "text", "general_knowledge", "unarticulable"]`): `explicit`, the statement shows its link to the anchor; `text`, it doesn't, and its document makes the link; `general_knowledge`, it doesn't, and general knowledge makes the link; `unarticulable`, no link was found. |

### 5.4 Inferred claims (`inferred_claims`)

One row per inferred claim. Primary key: `id`. Foreign key: `actor_id` → `inferred_actors.id`.

| Field | Type | Status | Null | Purpose | Description |
| --- | --- | --- | --- | --- | --- |
| `id` | string | required | no | method | Claim id, unique in the snapshot. |
| `actor_id` | string | required | no | method | The actor making the claim. |
| `text` | string | required | no | analysis | The claim, restated as one English text. |
| `text_short` | string | conventional | yes | analysis | A shorter version of the claim, in English. |
| `inferred_at` | datetime | required | no | method | When the claim was inferred. |
| `inference_tool` | string | required | no | method | Name of the claim inference tool. |
| `inference_version` | string | required | no | method | Version of that tool. |
| `start_date` | date | conventional | yes | analysis | First day of the period over which the actor made the claim, e.g. the earliest publication date among the source documents of its statements. |
| `end_date` | date | conventional | yes | analysis | Last day of that period. When both dates are given, `start_date ≤ end_date`. |
| `articulation` | string | conventional | yes | analysis | How the claim connects to the corpus's topic anchor, derived from its statements' (constraint `"enum": ["explicit", "connected", "unarticulable"]`): `explicit`, one of its statements shows its link to the anchor; `connected`, none does, and `context` says how it connects; `unarticulable`, none connects. |
| `context` | string | conventional | yes | analysis | For a `connected` claim, one or two English sentences on how it connects to the topic anchor, written away from its statements' wording; null otherwise. |

A claim's statements are the rows of `inferred_statements` whose `claim_id` equals its `id`; the list is not stored on the claim. Every claim MUST have at least one statement.

`start_date` and `end_date` MUST be declared together or not at all. How they are determined is up to claim inference and is described in `snapshot.claim_inference.description` (section 4.2).

### 5.5 Conventional resources: claim map (`claim_map`)

A **conventional resource** is optional: a bundle MAY carry it. When it does, it MUST carry its name, be stored at `data/<resource name>.csv`, and declare the fields, types, constraints and keys given here, as a standard resource does (section 6.1). In its table, *required* means the column MUST be present when the resource is. Further columns are flex fields (section 6.2). It MAY carry `sharing` (section 4.6) and `purpose` (section 4.7) as a whole, like an extra resource: they apply to the fields that carry none and that this section doesn't define.

`claim_map` places the inferred claims on a two-dimensional map and groups them in clusters, one row per claim. Primary key: `claim_id`. Foreign key: `claim_id` → `inferred_claims.id`. A map SHOULD cover every claim (warning `claim-map-incomplete`). How the map was made (embedding, layout, clustering) is recorded by the revision that wrote it (section 4.5): the specification prescribes no method.

| Field | Type | Status | Null | Purpose | Description |
| --- | --- | --- | --- | --- | --- |
| `claim_id` | string | required | no | method | The claim. |
| `x` | number | required | no | analysis | Horizontal position of the claim on the map, in map units, which have no physical unit. |
| `y` | number | required | no | analysis | Vertical position of the claim on the map, in map units, pointing up. |
| `radius` | number | required | no | method | Radius of the claim's dot, in map units. Above 0: the validator checks it, and the field declares no constraint for it (frictionless-py doesn't accept `exclusiveMinimum` in every version of section 9.4). |
| `cluster` | integer | required | no | analysis | The claim's cluster. Minimum −1: −1 for noise, a claim in no cluster. Clusters SHOULD be numbered from 0, the largest, by decreasing size. |

## 6. Field categories and documentation

Every field is either standard (defined by this specification) or flex (defined by the producer), and every field of either kind MUST be documented in the descriptor with a type and a non-empty description.

### 6.1 Standard fields

- Required fields MUST be declared with the name, type, format and constraints of section 5: `"constraints": {"required": true}` on every non-null field, the listed minimums and `enum` with the listed values, the timestamp format of section 3.3 on `datetime` fields, and `"format": "uri"` on `url`.
- Conventional fields, and the fields of a conventional resource (section 5.5), when present, MUST be declared the same way. A producer that records one of these things MUST use the conventional name rather than a flex field.
- A standard field MAY declare further constraints, which can only make the bundle stricter: for instance `required` on a conventional field the producer always fills, or an `enum` on `source_documents.type`. It MUST NOT drop or change a constraint of section 5.
- Descriptions of standard fields MAY be reworded, but SHOULD be copied from Appendix A.

### 6.2 Flex fields

A flex field is any further column the producer finds useful, e.g. `paywalled` on documents or `sentiment` on statements.

- It MUST have a Table Schema type, and SHOULD use the most specific one (`integer`, `number`, `boolean`, `date`, `datetime`, `array`) rather than `string`. Its values follow section 3.3 like those of standard fields.
- Its `description` MUST say what the field holds and, where relevant, how it was computed and its unit.
- Its name SHOULD match `^[a-z][a-z0-9_]*$`.
- It may sit anywhere in the column order.
- It cannot collide with a standard field: field names are unique within a schema, so a column bearing a standard name *is* that standard field and is checked as such.
- Consumers MUST NOT fail on flex fields they do not know. A consumer that depends on a particular flex field agrees on it with the producer outside this specification and SHOULD check that the field is present.

Standard names, of fields, resources and `snapshot` properties alike, are those of the bundle's declared `spec_version`. If a later minor version adds a conventional field `x`, a column `x` in an older bundle is still a flex field and keeps its documented meaning; likewise, an extra resource in an older bundle keeps its meaning if a later version gives its name to a standard or conventional resource (section 8).

### 6.3 Corpus-level flex attributes

Attributes of the snapshot as a whole go in `snapshot.corpus_attributes` (section 4.2), each with a `name`, a `value`, a `description` and a `sharing` label (section 4.6), and optionally a `purpose` (section 4.7).

One attribute is conventional: when present, it MUST have this name and meaning.

| Name | Value | Meaning |
| --- | --- | --- |
| `topic_anchor` | non-empty string | An English description of the centre of the corpus's discussion, which the `articulation` fields of statements and claims refer to. Required when either is declared. |

### 6.4 Extra resources

A bundle MAY contain further tabular resources, for instance an `outlets` table. Each MUST follow the rules of sections 3 and 4.3, carry a name other than those of section 5 (a resource named after a conventional resource is that resource, and is checked as such), and be stored at `data/<resource name>.csv`, like the standard tables. Every field of an extra resource is documented like a flex field (section 6.2), and its schema SHOULD declare a primary key. An extra resource MAY declare a `sharing` label (section 4.6) and a `purpose` (section 4.7) for its fields as a whole. A flex field of a standard table MAY reference an extra resource through a foreign key (e.g. `source_documents.outlet_id` → `outlets.id`). Consumers MUST ignore extra resources they do not know.

## 7. Validation

Each check yields either an **error**, which makes the bundle invalid, or a **warning**, which is reported but does not. Producers MUST NOT publish a bundle with errors and consumers MUST refuse one; both SHOULD run the reference validator (section 7.3) and show warnings to a human.

The reference validator is authoritative for this section: a bundle is valid when the reference validator reports no error for it. Where the reference validator and this text disagree, the validator's behaviour prevails, and the disagreement is resolved in the next release of the specification or of the validator. Software that cannot run the reference validator (a consumer written in another language, for instance) MAY reimplement the checks, and MUST then reach the same verdict on every bundle.

Each problem is reported once, under one code: a problem that frictionless already reports is not reported again by a custom check. For instance, `char_end = 0` is `cell-invalid` (it breaks the minimum), not `offsets-out-of-range`.

### 7.1 Errors

| Code | Raised when | Detected by |
| --- | --- | --- |
| `descriptor-invalid` | `datapackage.json` is missing, is not JSON, or is not a valid Data Package v2 descriptor (any error frictionless reports on the package or on a resource's definition). | custom, frictionless |
| `spec-version-unsupported` | `snapshot.spec_version` is missing, is not `MAJOR.MINOR.PATCH`, or has a major version the validator does not support. | custom |
| `descriptor-property-invalid` | A property of section 4.1 or 4.2 breaks its rule: the `$schema` value, the `name` pattern, the `created` format, a missing `snapshot.producer.name` or `snapshot.producer.version`, a `corpus_attributes` entry that is incomplete, badly named or duplicated, or whose `purpose` is neither `analysis` nor `method`, or a `snapshot` property that the declared version does not define. | custom |
| `resource-missing` | One of the four standard resources is not declared, is declared with another path, or its file is absent. | custom |
| `resource-definition-invalid` | A resource breaks section 4.3 (another `type`, `format`, `mediatype` or `encoding`, a schema that is not inline, a `dialect`, a schema-level `missingValues` or `fieldsMatch`, a malformed foreign key or one that references an undeclared resource), or an extra or conventional resource breaks section 6.4 or 5.5 (a standard name, a path other than `data/<resource name>.csv`, a file absent), or a resource's `purpose` breaks section 4.7 (on a standard resource, or neither `analysis` nor `method`). | custom |
| `key-definition-mismatch` | A standard resource, or a conventional resource the bundle carries, does not declare the primary key or a foreign key of section 5, or declares it differently. | custom |
| `field-missing` | A required field of section 5 is not declared (in a conventional resource, when the resource is present), or only one of `start_date` and `end_date` is. | custom |
| `field-definition-mismatch` | A standard field is declared with another type or format than section 5, drops or changes one of its constraints (section 6.1), or declares another `purpose` than section 5. | custom |
| `field-definition-invalid` | A flex field declares no type or an unknown one, a field declares a representation option forbidden by section 3.2, a flex `datetime` or `date` field declares another format than section 3.3, or a field's `purpose` is neither `analysis` nor `method`. | custom |
| `field-undocumented` | A field, standard or flex, has no non-empty `description`. | custom |
| `csv-format-invalid` | A CSV file is empty, is not valid UTF-8, starts with a byte order mark, or does not end every record with `\n` alone (section 3.2). | custom |
| `header-mismatch` | A CSV header differs from the declared field list (frictionless `incorrect-label`, `missing-label`, `extra-label`, `blank-label`, `duplicate-label`). | frictionless, custom |
| `row-invalid` | A row has more or fewer cells than the header, or is blank (frictionless `extra-cell`, `missing-cell`, `blank-row`). | frictionless |
| `cell-invalid` | A value does not parse as its declared type or breaks a constraint (frictionless `type-error`, `constraint-error`): a null in a non-null field, a timestamp with an offset, a negative offset, a `kind` outside its list. Also raised when a timestamp, date or boolean parses but is not written exactly as section 3.3 requires. | frictionless, custom |
| `duplicate-id` | An `id` appears twice in one resource (frictionless `primary-key`). | frictionless |
| `dangling-reference` | A foreign key points to no row (frictionless `foreign-key`). | frictionless |
| `claim-without-statements` | No statement references a claim. | custom |
| `claim-dates-invalid` | A claim's `start_date` is later than its `end_date`. | custom |
| `offsets-out-of-range` | A statement breaks `char_start < char_end ≤ source_text_length`. | custom |
| `aliases-invalid` | `raw_actor_aliases` is not a non-empty array of non-empty strings. | custom |
| `claim-status-invalid` | A statement's `claim_status` disagrees with its `claim_id`: `claimed` with a null `claim_id`, or `set-aside` or `claim-rejected` with one. (A value outside the three is `cell-invalid`.) | custom |
| `articulation-without-anchor` | `inferred_statements` or `inferred_claims` declares `articulation`, and `snapshot.corpus_attributes` has no `topic_anchor` with a non-empty string value (section 6.3). | custom |
| `report-invalid` | `snapshot.reports` is not a list, or an entry breaks section 4.4: a missing or empty key, a `path` that is not of the required form or points to a file absent from the bundle, `links` that is not an object of strings; or `reports/index.html` is missing while reports are listed. | custom |
| `report-link-invalid` | A link template breaks section 4.4: it names a resource that is not declared or a field its resource does not declare, has a brace outside a placeholder, a scheme, a query or a backslash, or does not lead under `reports/`; or, for a row, its link is not a path under `reports/` with the path rules of section 4.4 (a value of `..`, for instance). A link that leads to no file is not an error: the row has no link. Fragments are not checked. | custom |
| `revision-invalid` | `snapshot.revisions` is not a list, or an entry breaks section 4.5: a missing or ill-typed key, revision numbers that are not 1…n, an `at` in the wrong format, earlier than `created` or than the previous entry's, a `tool` without a name, or without a version though not `manual`, an empty `writes`, or a `reads` or `writes` item that is not a resource name, a `resource.field` or a path under `reports/`. | custom |
| `sharing-invalid` | A `sharing` label is neither `public` nor `restricted`, a standard resource carries one, or `snapshot.files` is not a list of objects with a `path` of the form section 4.6 requires and a `sharing` label. | custom |
| `table-invalid` | frictionless reports an error on a resource that no code above covers. The message names frictionless's error type. | frictionless |

### 7.2 Warnings

| Code | Raised when |
| --- | --- |
| `statement-set-aside` | Some statements were set aside by claim inference (`claim_status` `set-aside`; section 2, rule 3). Reported once, with their count. |
| `statement-claim-rejected` | Some statements belong to a claim that was left out of the bundle (`claim_status` `claim-rejected`; section 2, rule 3). Reported once, with their count. |
| `actor-without-claims` | No claim references an actor. |
| `source-text-changed` | A statement's `source_text_length` differs from the current length of its document's `text`; its excerpt location is approximate (section 9.1). |
| `published-at-missing` | `source_documents` has no `published_at` column, or some of its values are null. |
| `duplicate-origin` | Two documents share the same (`origin_system`, `origin_id`). |
| `duplicate-actor-name` | Two actors share the same `canonical_name`. |
| `text-not-normalised` | A document's `text` is not in Unicode NFC, or contains `\r` (section 3.4). |
| `flex-name-style` | A flex field name does not match `^[a-z][a-z0-9_]*$`. |
| `recommended-property-missing` | `title`, `snapshot.statement_inference.description`, `snapshot.claim_inference.description`, or a resource's `description` (section 4.3) is missing. Reported once per missing property. |
| `layer-stale` | A revision is stale (section 4.5): a later revision writes an item that overlaps one it read, and neither that revision nor a later one writes again everything it wrote. The message names both revisions. |
| `sharing-undeclared` | A field, a corpus attribute or a file has no `sharing` label, and counts as `restricted` (section 4.6). Reported once per resource, once for the attributes and once for the files, with the names. |
| `claim-map-incomplete` | Some claims have no row in `claim_map` (section 5.5). Reported once, with their count. |
| `spec-version-newer-minor` | The bundle declares a minor version newer than the validator knows. The validator then treats fields it does not know as flex fields and resources it does not know as extra resources, and ignores `snapshot` properties it does not know. |

Other SHOULD rules of this specification, such as the spelling of new `source_documents.type` values or copying descriptions from Appendix A, are not checked.

Some warnings report situations that this specification allows: statements set aside or whose claim was rejected, changed texts, homonyms, undated documents. A producer whose pipeline produces them by design allows those codes explicitly in strict mode (section 7.3).

### 7.3 Reference validator

The reference validator is the Python package `obs-corpus-snapshot` (import name `obs_corpus_snapshot`), maintained in the same repository as this specification. Producers and consumers both depend on it; install it from a clone of the repository with `pip install .`. It requires Python 3.10 or later and frictionless-py (section 9.4).

- Entry point: `validate(path, *, strict=False, allow=()) -> Report`, where `path` is a zip, a bundle folder or a `datapackage.json`. It raises `UnreadableBundleError` when the path cannot be read.
- `Report` holds `valid` (true when there are no errors), `errors` and `warnings` (lists of issues), `spec_version` (as declared by the bundle) and `stats`: `rows` (row count per resource), `set_aside_statements`, `claim_rejected_statements`, `documents_with_changed_text` and `report_links` (for each link template of `snapshot.reports`: its `report`, `resource` and `template`, the `rows` that have a value for every placeholder, and those `linked` to a file of the bundle). `to_dict()`, `to_json()` and `format_text()` serialise it.
- Each issue holds `code` (from the tables above), `severity`, `message`, `count` (number of occurrences), and where applicable `resource`, `field`, `row_ids` (the key of the first 20 affected rows: their `id`, or the primary key of section 5, `claim_id` in `claim_map`) and `row_numbers` (their position in the CSV file, the header being row 1). Occurrences with the same code, resource, field and kind of problem form one issue, so a problem repeated on many rows is reported once.
- Command line: `snapshot-validate PATH [--json] [--strict [--allow CODE]...]`, also available as `python -m obs_corpus_snapshot`. Exit code 0 when valid, 1 when there are errors, 2 when the path cannot be read. `--strict` (`strict=True`) turns warnings into errors, except those whose code is given with `--allow` (repeatable); it is meant for producers' continuous integration.
- Implementation: the descriptor is checked first (sections 4 to 6), then the raw bytes of each CSV file (byte order mark, line terminators). frictionless-py then validates the tables against an *effective* descriptor: the declared one with the representation options of section 3.2 removed, the CSV dialect fixed, and the types, formats, constraints and keys of section 5 imposed, so that the data is checked against this specification even where the descriptor departs from it. Its error types are mapped to the codes above. Finally the custom row checks read the CSV files with Python's `csv` module. Custom checks skip the cells and rows frictionless already flagged, and the tables whose header does not match.
- Helpers: `sharing(descriptor, files=())` returns the effective label of every field (as `resource.field`), every corpus attribute, and each bundle-relative path in `files`, by the precedence of section 4.6. `purpose(descriptor)` returns the purpose of every field and every corpus attribute, by the precedence of section 4.7, standard fields taking theirs from the tables of the latest version the validator knows.
- Rules are applied as defined by the bundle's declared `spec_version` (section 8). This version of the validator supports major version 2; bundles of major version 1 are checked with release 1.0.0 of the validator.

## 8. Versioning and compatibility

This specification is versioned `MAJOR.MINOR.PATCH`, and every bundle declares the version it conforms to in `snapshot.spec_version`; this is the field that guarantees producer–consumer compatibility.

| Change | Examples | Version bump |
| --- | --- | --- |
| Clarification, no change to what is valid | Rewording, a new example | PATCH |
| Backward-compatible addition | A new conventional field, a new optional resource, a new warning, a new optional `snapshot` property | MINOR |
| Anything else | A new required field or error, a rename, a type change | MAJOR |

Rules:

1. Producers MUST write the version they implement.
2. Consumers MUST refuse a bundle whose major version they do not support.
3. A consumer built for version N.y can read any N.x bundle of the same major version N. When x > y, it treats fields it does not know as flex fields and resources it does not know as extra resources, and ignores `snapshot` properties it does not know. Whatever x and y, it interprets a column as a conventional field only if the bundle's declared version defines that field.
4. The validator applies the rules of the bundle's declared version, including its standard names (section 6.2).

## 9. Implementation notes (informative)

This section is advice, not requirements.

### 9.1 Locating an excerpt after the text changed

When a document's current text length *L* differs from a statement's `source_text_length` *L₀*, a reviewing interface estimates the excerpt by scaling both offsets by the same ratio, clamped to the text:

```math
\text{start}' = \operatorname{round}\!\left(\text{char\_start} \times \frac{L}{L_0}\right), \qquad \text{end}' = \operatorname{round}\!\left(\text{char\_end} \times \frac{L}{L_0}\right)
```

The result is a focus hint, not an exact span; widening it by a margin (a sentence or a few hundred characters) is sensible.

### 9.2 Reading a snapshot with pandas

```python
import json, zipfile
import pandas as pd

z = zipfile.ZipFile("swiss-dailies_20261029T101100Z.zip")
meta = json.load(z.open("datapackage.json"))
assert meta["snapshot"]["spec_version"].split(".")[0] == "2"

def read(file):
    return pd.read_csv(z.open(f"data/{file}.csv"), dtype=str,
                       keep_default_na=False, na_values=[""])

docs, actors, statements, claims = (read(f) for f in
    ["source_documents", "inferred_actors",
     "inferred_statements", "inferred_claims"])

# Each inferred statement with its claim's actor (NaN for statements in no claim)
st = statements.merge(claims[["id", "actor_id"]],
                      left_on="claim_id", right_on="id",
                      how="left", suffixes=("", "_claim"))
```

- The snippet assumes a bundle that has passed the reference validator (section 7).
- `keep_default_na=False, na_values=[""]` makes only empty cells missing. Without it, pandas reads strings such as `NA`, `null` or `None` as missing, which corrupts names and texts.
- Reading everything as strings and casting afterwards keeps ids intact (`007` stays `007`). Cast offsets with `astype(int)`, timestamps and dates with `pd.to_datetime(col, utc=True)`, booleans with `col.map({"true": True, "false": False})`, and array columns with `col.map(json.loads, na_action="ignore")` (array cells may be null, and `json.loads` fails on the resulting `NaN`).
- To get typed values directly, frictionless-py works too: `Package(path).get_resource("inferred_statements").read_rows()` returns Python datetimes, integers and lists. Its datetimes are naive, because the `Z` is a literal in the declared format; attach UTC with `value.replace(tzinfo=datetime.timezone.utc)`.

### 9.3 Writing a snapshot

- Write CSVs with `csv.writer(fh, lineterminator="\n")` on files opened with `newline=""` and `encoding="utf-8"`.
- Convert values to strings before writing: arrays with `json.dumps(value, ensure_ascii=False)`, timestamps with `value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`, dates with `value.isoformat()`, booleans as `"true"` or `"false"` (`csv.writer` would write Python's `True` and `False`), and `None` for nulls.
- Start the descriptor from Appendix A, add the conventional and flex fields the bundle carries, and keep field order identical to the CSV header.
- Zip the folder's contents, not the folder, so `datapackage.json` sits at the archive root.
- Run the validator in `--strict` mode before publishing, allowing the warnings your pipeline produces by design, e.g. `snapshot-validate bundle.zip --strict --allow statement-set-aside`.

### 9.4 Frictionless version

frictionless-py 5.19 to 5.21 validate conforming bundles both as a folder and as a zip, offline, keep the custom `snapshot` property, and report dangling foreign keys, duplicate ids, nulls in required fields, malformed arrays, and timestamps with an offset, without `Z` or with fractional seconds. Version 5.18 misses some dangling foreign keys (a claim pointing to no actor, for instance), hence the pin `frictionless>=5.19,<6`.

frictionless-py also accepts a few things this specification forbids: unpadded date and time components, boolean spellings other than `true` and `false`, a byte order mark, `\r\n` line endings, the representation options of section 3.2, and, when a resource declares no dialect, another delimiter than the comma, which it guesses from the file. The reference validator checks those itself; software that validates with frictionless-py alone does not enforce this specification.

## 10. Out of scope

Topics deliberately left out of this version:

- **Comparing snapshots.** Ids carry no meaning across snapshots, though they keep theirs across the revisions of one snapshot (section 4.5). The only reliable cross-snapshot key is (`origin_system`, `origin_id`) for source documents; statements, claims and actors cannot be matched between two snapshots, and consumers that update from a newer snapshot regenerate their derived data. A later version could let producers declare stable ids per resource, with rules for when an id must change.
- **Monitoring actor reconciliation.** Raw aliases are kept on statements, but how they map to actors is not recorded.
- **Inference methods.** How statements, claims and actors are inferred is up to the producer. The specification only records which tool and version produced each statement and claim, and the producer's prose description of the processes (section 4.2).

## Appendix A. Example descriptor

A complete `datapackage.json` for a bundle that carries every standard field, two flex fields (`paywalled`, and `inference_profile`, whose `purpose` is `method`), two corpus attributes (one of them the conventional `topic_anchor`), one report, the conventional resource `claim_map`, and two revisions (a hand edit, then the map), with a sharing label on everything, with `published_at` declared at day precision. It validates with frictionless-py 5.19 to 5.21, and is the descriptor of the example bundle `examples/swiss-dailies/` in the specification's repository. Producers can start from it and delete the conventional fields they do not use.

```json
{
  "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
  "name": "swiss-dailies",
  "title": "Swiss daily newspapers",
  "created": "2026-10-29T10:11:00Z",
  "snapshot": {
    "spec_version": "2.1.0",
    "producer": {"name": "snapshot-builder", "version": "0.4.2"},
    "statement_inference": {"description": "Statements extracted from each document by Karaage; see its release notes for the model per version."},
    "claim_inference": {"description": "Statements by the same reconciled actor grouped when semantically similar and published within 7 days of each other. Aliases reconciled by name clustering and manual review. start_date and end_date are the earliest and latest publication dates of the documents of a claim's statements."},
    "corpus_attributes": [
      {"name": "country", "value": "CH", "description": "Country of the outlets (ISO 3166-1 alpha-2).", "sharing": "public"},
      {"name": "topic_anchor", "value": "The discussion is about public transport fares: what riders pay, who decides it, and how the service is funded.", "description": "The centre of the corpus's discussion, which articulation refers to.", "sharing": "public"}
    ],
    "reports": [
      {"path": "reports/statements/index.html", "step": "Infer statements", "mediatype": "text/html",
       "description": "How statements were inferred, with a page per document that anchors each of its statements.",
       "links": {"source_documents": "reports/statements/{id}.html",
                 "inferred_statements": "reports/statements/{source_document_id}.html#{id}"}}
    ],
    "revisions": [
      {"revision": 1, "at": "2026-10-30T08:15:00Z", "tool": {"name": "manual"},
       "description": "Renamed actor-3, given as Die regionalen Verkehrsbetriebe, to its English name.",
       "reads": [], "writes": ["inferred_actors.canonical_name"]},
      {"revision": 2, "at": "2026-10-31T09:00:00Z", "tool": {"name": "claim-mapper", "version": "1.0.0"},
       "description": "Added claim_map: where each claim sits on a map of the claims' texts, and its cluster.",
       "reads": ["inferred_claims.id", "inferred_claims.text"], "writes": ["claim_map"]}
    ],
    "files": [
      {"path": "reports/", "sharing": "restricted", "description": "The reports of the steps that made the bundle, which quote the documents."}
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
      "description": "One row per source document: a text as collected (an article, a post), with its full text, its bibliographic metadata, and how translation and statement inference went on it. Statements point to it by source_document_id.",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Document id, unique in the snapshot; statements point to it by source_document_id. It has no meaning outside the snapshot.", "sharing": "public"},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "Full text of the document, the English translation when the document was translated (original_text then holds the source). Statements' char_start and char_end point into it, in Unicode code points.", "sharing": "restricted"},
          {"name": "origin_system", "type": "string", "constraints": {"required": true}, "description": "System the document was obtained from (an API, a scraper, an archive), e.g. newsapi.", "sharing": "public"},
          {"name": "origin_id", "type": "string", "constraints": {"required": true}, "description": "Id of the document in origin_system: with origin_system, how to find the document again outside the snapshot.", "sharing": "public"},
          {"name": "type", "type": "string", "constraints": {"required": true}, "description": "Kind of document, e.g. article.", "sharing": "public"},
          {"name": "updated_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "Last time the document was created or modified in the corpus, in UTC.", "sharing": "public"},
          {"name": "published_at", "type": "date", "description": "Day the document was published.", "sharing": "public"},
          {"name": "title", "type": "string", "description": "Headline or title of the document, in English when the document was translated (original_title then holds the source's).", "sharing": "public"},
          {"name": "url", "type": "string", "format": "uri", "description": "Public URL of the document, where a reader can find it.", "sharing": "public"},
          {"name": "outlet", "type": "string", "description": "Name of the outlet that published the document.", "sharing": "public"},
          {"name": "author", "type": "string", "description": "The document's author or byline, as given; null when unknown.", "sharing": "public"},
          {"name": "author_source", "type": "string", "description": "How author was found: metadata, given by the system the document came from; text, inferred from the document's text; manual, entered by a person. Null when author is.", "sharing": "public"},
          {"name": "license", "type": "string", "description": "The document's licence, as given, e.g. CC BY 4.0; null when unknown.", "sharing": "public"},
          {"name": "language", "type": "string", "description": "BCP 47 language tag of the document's text, e.g. fr. Statements and claims are in English whatever it is.", "sharing": "public"},
          {"name": "main_point", "type": "string", "description": "The document's main point, in English, as identified by the producer's analysis.", "sharing": "restricted"},
          {"name": "translation_status", "type": "string", "constraints": {"enum": ["translated", "passed-on", "failed"]}, "description": "How translation went: translated, text and title are English translations of original_text and original_title; passed-on, the document was not in a language translation handles and was kept as it was; failed, translation failed. Null when the document was not given to translation.", "sharing": "public"},
          {"name": "original_text", "type": "string", "description": "The source text of a translated document, before translation; null otherwise.", "sharing": "restricted"},
          {"name": "original_title", "type": "string", "description": "The source title of a translated document, before translation; null otherwise.", "sharing": "public"},
          {"name": "original_language", "type": "string", "description": "BCP 47 language tag of a translated document's source; null otherwise.", "sharing": "public"},
          {"name": "inference_status", "type": "string", "constraints": {"enum": ["ok", "partial", "failed"]}, "description": "How statement inference went on the document: ok, in full; partial, some parts failed and statements may be missing; failed, it has no statements.", "sharing": "public"},
          {"name": "paywalled", "type": "boolean", "description": "Flex: true when the article was behind a paywall at collection time.", "sharing": "public"}
        ],
        "primaryKey": ["id"]
      }
    },
    {
      "name": "inferred_actors",
      "type": "table",
      "path": "data/inferred_actors.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "description": "One row per inferred actor: a person or an organisation that makes claims, reconciled by claim inference across the names the documents give it. Claims point to it by actor_id; a statement reaches its actor through its claim.",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Actor id, unique in the snapshot; claims point to it by actor_id.", "sharing": "public"},
          {"name": "canonical_name", "type": "string", "constraints": {"required": true}, "description": "The actor's name, as claim inference settled on it among the names the documents give (statements keep those in raw_actor_aliases).", "sharing": "public"},
          {"name": "kind", "type": "string", "constraints": {"enum": ["person", "organisation"]}, "description": "Kind of actor: person or organisation; null when unknown.", "sharing": "public"}
        ],
        "primaryKey": ["id"]
      }
    },
    {
      "name": "inferred_statements",
      "type": "table",
      "path": "data/inferred_statements.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "description": "One row per inferred statement: a short English statement that an actor makes in one excerpt of one source document, as statement inference found it, with the position of that excerpt in the document's text. A statement normally belongs to one claim (claim_id); claim_status says why one belongs to none. Kept mainly to retrace how the claims were made.",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Statement id, unique in the snapshot.", "sharing": "public"},
          {"name": "source_document_id", "type": "string", "constraints": {"required": true}, "description": "The document the statement was inferred from (source_documents.id).", "sharing": "public"},
          {"name": "claim_id", "type": "string", "description": "The claim the statement belongs to (inferred_claims.id); null when it is in no claim, and claim_status says why.", "sharing": "public"},
          {"name": "claim_status", "type": "string", "constraints": {"required": true, "enum": ["claimed", "set-aside", "claim-rejected"]}, "description": "Whether the statement is in a claim: claimed, in the claim of claim_id; set-aside, kept out of every claim by claim inference; claim-rejected, in a claim left out of the bundle.", "sharing": "public"},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "The statement, in English: what the actor says or holds in one excerpt of the document, rephrased by statement inference. Its actor is its claim's.", "sharing": "restricted"},
          {"name": "inferred_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "When the statement was inferred, in UTC.", "sharing": "public"},
          {"name": "inference_tool", "type": "string", "constraints": {"required": true}, "description": "Name of the statement inference tool, e.g. karaage.", "sharing": "public"},
          {"name": "inference_version", "type": "string", "constraints": {"required": true}, "description": "Version of the statement inference tool.", "sharing": "public"},
          {"name": "source_text_length", "type": "integer", "constraints": {"required": true, "minimum": 1}, "description": "Length of the document's text when the statement was inferred, in Unicode code points. When it differs from the text's current length, the text changed since, and the offsets are approximate.", "sharing": "public"},
          {"name": "char_start", "type": "integer", "constraints": {"required": true, "minimum": 0}, "description": "Start of the excerpt the statement was inferred from, in the document's text: 0-based, inclusive, in Unicode code points.", "sharing": "public"},
          {"name": "char_end", "type": "integer", "constraints": {"required": true, "minimum": 1}, "description": "End of that excerpt, exclusive, in Unicode code points: the excerpt is text[char_start:char_end].", "sharing": "public"},
          {"name": "raw_actor_aliases", "type": "array", "description": "The names statement inference gave the speaker in this document, before claim inference reconciled them into an actor (JSON array).", "sharing": "public"},
          {"name": "articulation", "type": "string", "constraints": {"enum": ["explicit", "text", "general_knowledge", "unarticulable"]}, "description": "How the statement connects to the topic anchor (the corpus attribute topic_anchor): explicit, it shows its link; text, its document makes the link; general_knowledge, general knowledge makes it; unarticulable, no link was found.", "sharing": "public"},
          {"name": "inference_profile", "type": "string", "description": "Flex: the settings profile of the statement inference tool.", "sharing": "public", "purpose": "method"}
        ],
        "primaryKey": ["id"],
        "foreignKeys": [{"fields": ["source_document_id"], "reference": {"resource": "source_documents", "fields": ["id"]}}, {"fields": ["claim_id"], "reference": {"resource": "inferred_claims", "fields": ["id"]}}]
      }
    },
    {
      "name": "inferred_claims",
      "type": "table",
      "path": "data/inferred_claims.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "description": "One row per inferred claim: one or more similar statements by the same actor over a short period, restated as one English text by claim inference. The main unit of analysis. Its statements are the rows of inferred_statements whose claim_id is its id.",
      "schema": {
        "fields": [
          {"name": "id", "type": "string", "constraints": {"required": true}, "description": "Claim id, unique in the snapshot; its statements point to it by claim_id.", "sharing": "public"},
          {"name": "actor_id", "type": "string", "constraints": {"required": true}, "description": "The actor who makes the claim (inferred_actors.id).", "sharing": "public"},
          {"name": "text", "type": "string", "constraints": {"required": true}, "description": "The claim, in English: what the actor claims, restated by claim inference as one text from one or more similar statements made over a short period.", "sharing": "public"},
          {"name": "text_short", "type": "string", "description": "A short version of the claim, in English, for labels and lists; null when there is none.", "sharing": "public"},
          {"name": "inferred_at", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "constraints": {"required": true}, "description": "When the claim was inferred, in UTC.", "sharing": "public"},
          {"name": "inference_tool", "type": "string", "constraints": {"required": true}, "description": "Name of the claim inference tool.", "sharing": "public"},
          {"name": "inference_version", "type": "string", "constraints": {"required": true}, "description": "Version of the claim inference tool.", "sharing": "public"},
          {"name": "start_date", "type": "date", "description": "First day of the period over which the actor made the claim; snapshot.claim_inference says how it was determined.", "sharing": "public"},
          {"name": "end_date", "type": "date", "description": "Last day of that period.", "sharing": "public"},
          {"name": "articulation", "type": "string", "constraints": {"enum": ["explicit", "connected", "unarticulable"]}, "description": "How the claim connects to the topic anchor, from its statements': explicit, one of them shows its link; connected, none does, and context says how it connects; unarticulable, none connects.", "sharing": "public"},
          {"name": "context", "type": "string", "description": "For a connected claim, one or two English sentences on how it connects to the topic anchor; null otherwise.", "sharing": "public"}
        ],
        "primaryKey": ["id"],
        "foreignKeys": [{"fields": ["actor_id"], "reference": {"resource": "inferred_actors", "fields": ["id"]}}]
      }
    },
    {
      "name": "claim_map",
      "type": "table",
      "path": "data/claim_map.csv",
      "format": "csv",
      "mediatype": "text/csv",
      "encoding": "utf-8",
      "description": "One row per claim: its position on a two-dimensional map of the claims, and its cluster. The revision that wrote it (snapshot.revisions) records how the map was made.",
      "sharing": "public",
      "schema": {
        "fields": [
          {"name": "claim_id", "type": "string", "constraints": {"required": true}, "description": "The claim (inferred_claims.id)."},
          {"name": "x", "type": "number", "constraints": {"required": true}, "description": "Horizontal position on the map, in map units."},
          {"name": "y", "type": "number", "constraints": {"required": true}, "description": "Vertical position on the map, in map units, pointing up."},
          {"name": "radius", "type": "number", "constraints": {"required": true}, "description": "Radius of the claim's dot, in map units, above 0."},
          {"name": "cluster", "type": "integer", "constraints": {"required": true, "minimum": -1}, "description": "The claim's cluster, 0 for the largest; -1 for noise."}
        ],
        "primaryKey": ["claim_id"],
        "foreignKeys": [{"fields": ["claim_id"], "reference": {"resource": "inferred_claims", "fields": ["id"]}}]
      }
    }
  ]
}
```

## Appendix B. Changes

| Version | Date | Changes |
| --- | --- | --- |
| 1.0.0 | 29 October 2026 | First release. |
| 2.0.0 | 20 December 2026 | Reports: `reports/` replaces `monitoring/`, with `reports/index.html` as the page to open first; `snapshot.reports` lists the reports, with link templates from the rows of each resource to the pages that show them (section 4.4). `source_documents.monitoring_report_path` and the error `monitoring-report-invalid` are removed; the errors `report-invalid` and `report-link-invalid` are added. The short version moves from statements to claims: `inferred_statements.text_short` is removed, and `inferred_claims.text_short` added (conventional). Revisions: `snapshot.revisions` records the changes made to a bundle after its creation, with the error `revision-invalid`, the warning `layer-stale`, and the file name `<slug>_<created>_r<N>.zip` (section 4.5). Sharing: every field, corpus attribute and file is labelled `public` or `restricted` (field property and attribute key `sharing`, `snapshot.files`), anything unlabelled counting as `restricted`, with the error `sharing-invalid`, the warning `sharing-undeclared` and the helper `sharing()` (section 4.6). Claim status: `inferred_statements.claim_status` (required) says whether a statement is in a claim, was set aside, or belongs to a rejected claim, with the error `claim-status-invalid` and the warning `statement-claim-rejected`; `statement-set-aside` counts only statements set aside (section 2, rule 3). Defined fields: the conventional fields `translation_status`, `original_text`, `original_title`, `original_language` and `inference_status` of documents, `articulation` of statements and claims, `context` of claims, and the conventional corpus attribute `topic_anchor`, with the error `articulation-without-anchor` (sections 5 and 6.3). |
| 2.1.0 | 20 December 2026 | Sharing guidance (section 4.6): titles SHOULD be public; claims are public when claim inference checks or makes them distant from the source's wording, not from their statements'; `text_short` and `context` follow the claim's `text`; with a public source, everything can be public whatever the process. The pandas example of section 9.2 checks for major version 2. Source documents: the conventional fields `author`, `author_source` and `license` (section 5.1). Purpose: the property `purpose`, `analysis` or `method`, on fields, extra resources and corpus attributes, with each standard field's purpose in section 5 (section 4.7), and the helper `purpose()`. Conventional resources: optional resources defined when present, the first being `claim_map`, positions and clusters of the claims on a map (section 5.5), with the warning `claim-map-incomplete`. Descriptions: every resource SHOULD carry one (section 4.3), reported by `recommended-property-missing`; Appendix A gives one for each resource of section 5, and fuller field descriptions, written for a reader who knows nothing of the producer; `snapshot.files` entries MAY carry a `description`. Issues name rows by the primary key of section 5 (section 7.3). Clarifications where 2.0 named only the four standard resources or extra resources. |
