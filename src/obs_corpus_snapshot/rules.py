"""What the specification defines, version by version.

Everything the validator checks against (standard resources and fields, keys,
formats, issue codes) is declared here, so that a later minor version of the
specification can be added as a new ``Rules`` object without touching the
checks themselves.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

DATA_PACKAGE_PROFILE = "https://datapackage.org/profiles/2.0/datapackage.json"

TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9._-]*\Z")
FLEX_NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
SPEC_VERSION_RE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")

#: Field properties that would change how a CSV cell is read (section 3.2).
FORBIDDEN_FIELD_OPTIONS = (
    "missingValues",
    "trueValues",
    "falseValues",
    "decimalChar",
    "groupChar",
    "bareNumber",
)
#: Schema properties that would change how a CSV file is read (section 3.2).
FORBIDDEN_SCHEMA_OPTIONS = ("missingValues", "fieldsMatch")


@dataclass(frozen=True)
class FieldSpec:
    """A standard field of section 5."""

    name: str
    types: tuple[str, ...]
    required: bool  # the column MUST be present
    nullable: bool  # cells may be empty
    format: str | None = None  # for non-temporal types; temporal formats follow the type
    minimum: int | None = None
    enum: tuple[str, ...] | None = None
    purpose: str | None = None  # section 4.7, from 2.1; None where the version defines none

    def expected_format(self, declared_type: str | None) -> str | None:
        """Format the field must declare, given its declared type (None = no format)."""
        if declared_type == "datetime":
            return TIMESTAMP_FORMAT
        if declared_type == "date":
            return None
        return self.format


@dataclass(frozen=True)
class ForeignKeySpec:
    field: str
    resource: str
    reference_field: str = "id"


@dataclass(frozen=True)
class ResourceSpec:
    name: str
    fields: tuple[FieldSpec, ...]
    primary_key: tuple[str, ...] = ("id",)
    foreign_keys: tuple[ForeignKeySpec, ...] = ()

    @property
    def path(self) -> str:
        return f"data/{self.name}.csv"

    def field(self, name: str) -> FieldSpec | None:
        for f in self.fields:
            if f.name == name:
                return f
        return None


#: The values of the property purpose (section 4.7, from 2.1), and the one that applies when it is absent.
PURPOSES = ("analysis", "method")
DEFAULT_PURPOSE = "analysis"

#: The values of inferred_statements.claim_status (section 5.3).
CLAIM_STATUSES = ("claimed", "set-aside", "claim-rejected")


def _req(name: str, type_: str, *, nullable: bool = False, **kw) -> FieldSpec:
    return FieldSpec(name, (type_,), required=True, nullable=nullable, **kw)


def _conv(name: str, *types: str, **kw) -> FieldSpec:
    return FieldSpec(name, tuple(types), required=False, nullable=True, **kw)


SOURCE_DOCUMENTS = ResourceSpec(
    "source_documents",
    (
        _req("id", "string"),
        _req("text", "string"),
        _req("origin_system", "string"),
        _req("origin_id", "string"),
        _req("type", "string"),
        _req("updated_at", "datetime"),
        _conv("published_at", "datetime", "date"),
        _conv("title", "string"),
        _conv("url", "string", format="uri"),
        _conv("outlet", "string"),
        _conv("language", "string"),
        _conv("main_point", "string"),
        _conv("translation_status", "string", enum=("translated", "passed-on", "failed")),
        _conv("original_text", "string"),
        _conv("original_title", "string"),
        _conv("original_language", "string"),
        _conv("inference_status", "string", enum=("ok", "partial", "failed")),
    ),
)

#: 2.1 adds the author, how it was found, and the licence (section 5.1).
_SOURCE_DOCUMENTS_2_1 = ResourceSpec(
    "source_documents",
    tuple(
        f2
        for f in SOURCE_DOCUMENTS.fields
        for f2 in ((f, _conv("author", "string"), _conv("author_source", "string"), _conv("license", "string"))
                   if f.name == "outlet" else (f,))
    ),
)

#: 2.1 gives each standard field its purpose (section 4.7): these are there to retrace the method, the others are
#: elements to analyse.
METHOD_FIELDS_2_1 = {
    "source_documents": {"id", "origin_system", "origin_id", "updated_at", "translation_status", "inference_status",
                         "author_source"},
    "inferred_actors": {"id"},
    "inferred_statements": {"id", "source_document_id", "claim_id", "claim_status", "inferred_at", "inference_tool",
                            "inference_version", "source_text_length", "char_start", "char_end", "raw_actor_aliases"},
    "inferred_claims": {"id", "actor_id", "inferred_at", "inference_tool", "inference_version"},
}


def _with_purposes(resource: ResourceSpec) -> ResourceSpec:
    method = METHOD_FIELDS_2_1[resource.name]
    return replace(resource, fields=tuple(replace(f, purpose="method" if f.name in method else "analysis")
                                          for f in resource.fields))


SOURCE_DOCUMENTS_2_1 = _with_purposes(_SOURCE_DOCUMENTS_2_1)

#: A conventional resource (section 5.5, from 2.1): optional, and defined when present.
CLAIM_MAP = ResourceSpec(
    "claim_map",
    (
        _req("claim_id", "string", purpose="method"),
        _req("x", "number", purpose="analysis"),
        _req("y", "number", purpose="analysis"),
        _req("radius", "number", purpose="method"),  # above 0: a custom check (section 5.5)
        _req("cluster", "integer", minimum=-1, purpose="analysis"),
    ),
    primary_key=("claim_id",),
    foreign_keys=(ForeignKeySpec("claim_id", "inferred_claims"),),
)

INFERRED_ACTORS = ResourceSpec(
    "inferred_actors",
    (
        _req("id", "string"),
        _req("canonical_name", "string"),
        _conv("kind", "string", enum=("person", "organisation")),
    ),
)

INFERRED_STATEMENTS = ResourceSpec(
    "inferred_statements",
    (
        _req("id", "string"),
        _req("source_document_id", "string"),
        _req("claim_id", "string", nullable=True),
        _req("claim_status", "string", enum=CLAIM_STATUSES),
        _req("text", "string"),
        _req("inferred_at", "datetime"),
        _req("inference_tool", "string"),
        _req("inference_version", "string"),
        _req("source_text_length", "integer", minimum=1),
        _req("char_start", "integer", minimum=0),
        _req("char_end", "integer", minimum=1),
        _conv("raw_actor_aliases", "array"),
        _conv("articulation", "string", enum=("explicit", "text", "general_knowledge", "unarticulable")),
    ),
    foreign_keys=(
        ForeignKeySpec("source_document_id", "source_documents"),
        ForeignKeySpec("claim_id", "inferred_claims"),
    ),
)

INFERRED_CLAIMS = ResourceSpec(
    "inferred_claims",
    (
        _req("id", "string"),
        _req("actor_id", "string"),
        _req("text", "string"),
        _conv("text_short", "string"),
        _req("inferred_at", "datetime"),
        _req("inference_tool", "string"),
        _req("inference_version", "string"),
        _conv("start_date", "date"),
        _conv("end_date", "date"),
        _conv("articulation", "string", enum=("explicit", "connected", "unarticulable")),
        _conv("context", "string"),
    ),
    foreign_keys=(ForeignKeySpec("actor_id", "inferred_actors"),),
)


@dataclass(frozen=True)
class Rules:
    """The rules of one MAJOR.MINOR version of the specification."""

    major: int
    minor: int
    resources: dict[str, ResourceSpec]
    snapshot_properties: frozenset[str]
    #: Conventional fields that must be declared together: (resource, field, field).
    paired_fields: tuple[tuple[str, str, str], ...] = ()
    #: Whether the version defines the property purpose (section 4.7).
    purpose: bool = False
    #: Whether every resource should carry a description (section 4.3, from 2.1).
    resource_descriptions: bool = False
    #: Optional resources the version defines: when present, they follow their definition (section 5.5).
    conventional_resources: dict[str, ResourceSpec] = field(default_factory=dict)

    @property
    def version(self) -> str:
        return f"{self.major}.{self.minor}"


RULES_2_0 = Rules(
    major=2,
    minor=0,
    resources={
        r.name: r
        for r in (SOURCE_DOCUMENTS, INFERRED_ACTORS, INFERRED_STATEMENTS, INFERRED_CLAIMS)
    },
    snapshot_properties=frozenset(
        {"spec_version", "producer", "statement_inference", "claim_inference", "corpus_attributes", "reports", "revisions", "files"}
    ),
    paired_fields=(("inferred_claims", "start_date", "end_date"),),
)

RULES_2_1 = Rules(
    major=2,
    minor=1,
    resources={
        r.name: r
        for r in (SOURCE_DOCUMENTS_2_1, *(_with_purposes(r) for r in (INFERRED_ACTORS, INFERRED_STATEMENTS,
                                                                       INFERRED_CLAIMS)))
    },
    snapshot_properties=RULES_2_0.snapshot_properties,
    paired_fields=RULES_2_0.paired_fields,
    purpose=True,
    resource_descriptions=True,
    conventional_resources={"claim_map": CLAIM_MAP},
)

#: Known rule sets, by (major, minor). Major version 1 is checked by release 1.0.0 of the validator.
RULES = {(2, 0): RULES_2_0, (2, 1): RULES_2_1}

#: The latest version of the specification this validator implements.
LATEST_SPEC_VERSION = "2.1.0"

#: The folder of reports, and the page to open first (section 4.4).
REPORTS_FOLDER = "reports"
REPORTS_INDEX = "reports/index.html"


def rules_for(major: int, minor: int) -> Rules | None:
    """The rules to apply to a bundle declaring MAJOR.MINOR.

    For a minor version newer than any known, the newest known rules of the
    same major version are returned (the caller treats unknowns leniently).
    """
    candidates = [r for (ma, mi), r in RULES.items() if ma == major and mi <= minor]
    if not candidates:
        return None
    return max(candidates, key=lambda r: r.minor)


@dataclass(frozen=True)
class Code:
    code: str
    severity: str  # "error" or "warning"
    summary: str = field(compare=False)


#: Issue codes of section 7, in the order of the specification's tables.
CODES: dict[str, Code] = {
    c.code: c
    for c in (
        Code("descriptor-invalid", "error", "datapackage.json is missing, not JSON, or not a valid Data Package v2 descriptor."),
        Code("spec-version-unsupported", "error", "snapshot.spec_version is missing, malformed, or of an unsupported major version."),
        Code("descriptor-property-invalid", "error", "A property of section 4.1 or 4.2 breaks its rule, or a corpus attribute's purpose is invalid."),
        Code("resource-missing", "error", "A standard resource is not declared, has another path, or its file is absent."),
        Code("resource-definition-invalid", "error", "A resource breaks section 4.3, an extra resource breaks section 6.4, or a resource's purpose is invalid."),
        Code("key-definition-mismatch", "error", "A standard resource's primary key or foreign keys differ from section 5."),
        Code("field-missing", "error", "A required field is not declared, or only one of start_date and end_date is."),
        Code("field-definition-mismatch", "error", "A standard field differs from section 5 in type, format, constraints or purpose."),
        Code("field-definition-invalid", "error", "A field declares a forbidden representation option, no type, a wrong temporal format, or an unknown purpose."),
        Code("field-undocumented", "error", "A field has no non-empty description."),
        Code("csv-format-invalid", "error", "A CSV file is empty, not UTF-8, starts with a byte order mark, or does not end every record with \\n alone."),
        Code("header-mismatch", "error", "A CSV header differs from the declared field list."),
        Code("row-invalid", "error", "A row has more or fewer cells than the header, or is blank."),
        Code("cell-invalid", "error", "A value does not parse, breaks a constraint, or is not written exactly as section 3.3 requires."),
        Code("duplicate-id", "error", "An id appears twice in one resource."),
        Code("dangling-reference", "error", "A foreign key points to no row."),
        Code("claim-without-statements", "error", "No statement references a claim."),
        Code("claim-dates-invalid", "error", "A claim's start_date is later than its end_date."),
        Code("offsets-out-of-range", "error", "A statement breaks char_start < char_end <= source_text_length."),
        Code("aliases-invalid", "error", "raw_actor_aliases is not a non-empty array of non-empty strings."),
        Code("claim-status-invalid", "error", "A statement's claim_status disagrees with its claim_id."),
        Code("articulation-without-anchor", "error", "An articulation field is declared, and no topic_anchor corpus attribute."),
        Code("report-invalid", "error", "snapshot.reports or one of its entries breaks section 4.4, or reports/index.html is missing."),
        Code("report-link-invalid", "error", "A link template breaks section 4.4, or a row's link is not a path under reports/."),
        Code("revision-invalid", "error", "snapshot.revisions or one of its entries breaks section 4.5."),
        Code("sharing-invalid", "error", "A sharing label is not public or restricted, a standard resource carries one, or snapshot.files is malformed."),
        Code("table-invalid", "error", "frictionless reports another error on a resource."),
        Code("statement-set-aside", "warning", "Some statements were set aside by claim inference."),
        Code("statement-claim-rejected", "warning", "Some statements belong to a claim left out of the bundle."),
        Code("actor-without-claims", "warning", "No claim references an actor."),
        Code("source-text-changed", "warning", "A statement's source_text_length differs from its document's text length."),
        Code("published-at-missing", "warning", "source_documents has no published_at column, or some values are null."),
        Code("duplicate-origin", "warning", "Two documents share the same (origin_system, origin_id)."),
        Code("duplicate-actor-name", "warning", "Two actors share the same canonical_name."),
        Code("text-not-normalised", "warning", "A document's text is not in Unicode NFC, or contains \\r."),
        Code("flex-name-style", "warning", "A flex field name does not match ^[a-z][a-z0-9_]*$."),
        Code("recommended-property-missing", "warning", "title, an inference description or a resource's description is missing."),
        Code("layer-stale", "warning", "A later revision changed what a revision read, and nothing wrote that revision's output again."),
        Code("sharing-undeclared", "warning", "A field, a corpus attribute or a file has no sharing label, and counts as restricted."),
        Code("claim-map-incomplete", "warning", "Some claims have no row in claim_map."),
        Code("spec-version-newer-minor", "warning", "The bundle declares a minor version newer than the validator knows."),
    )
}

ERROR_CODES = tuple(c for c, v in CODES.items() if v.severity == "error")
WARNING_CODES = tuple(c for c, v in CODES.items() if v.severity == "warning")
