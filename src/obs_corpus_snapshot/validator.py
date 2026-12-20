"""The reference validator: section 7 of the specification.

``validate(path)`` runs in four stages:

1. the descriptor is read and checked against sections 4 to 6 (custom checks);
2. the raw bytes of every CSV file are checked (byte order mark, line endings);
3. frictionless-py validates the tables against an *effective* descriptor: the
   declared one, with the representation options of section 3.2 removed and
   the standard types, formats, constraints and keys of section 5 imposed, so
   that the data is checked against the specification even where the
   descriptor deviates from it (the deviation itself being reported in stage 1);
4. the custom row checks run over the CSV files with Python's ``csv`` module.

Each problem is reported once, under one code: frictionless's findings take
precedence, and custom checks skip the cells and rows frictionless flagged.
"""

from __future__ import annotations

import codecs
import contextlib
import copy
import csv
import json
import re
import sys
import tempfile
import unicodedata
import warnings
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Iterator
from urllib.parse import quote, unquote

from .report import IssueCollector, Report
from .sharing import LABELS, counted, field_label, file_label
from .rules import (
    DATA_PACKAGE_PROFILE,
    DATE_RE,
    FLEX_NAME_RE,
    FORBIDDEN_FIELD_OPTIONS,
    FORBIDDEN_SCHEMA_OPTIONS,
    PURPOSES,
    REPORTS_FOLDER,
    REPORTS_INDEX,
    SLUG_RE,
    SPEC_VERSION_RE,
    TIMESTAMP_FORMAT,
    TIMESTAMP_RE,
    FieldSpec,
    ResourceSpec,
    Rules,
    rules_for,
)

#: A placeholder of a link template (section 4.4), and the start of a URL scheme.
PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")

#: An item of a revision's writes or reads that names a resource or a field (section 4.5).
REVISION_ITEM_RE = re.compile(r"[a-z0-9][a-z0-9_-]*(\.[^./][^/]*)?\Z")

#: Upper bound on the errors frictionless collects; reaching it is flagged in the stats.
FRICTIONLESS_ERROR_LIMIT = 1_000_000

TABLE_SCHEMA_TYPES = frozenset(
    {
        "string", "number", "integer", "boolean", "object", "array", "list", "datetime", "date",
        "time", "year", "yearmonth", "duration", "geopoint", "geojson", "any",
    }
)

_HEADER_ERRORS = {"incorrect-label", "missing-label", "extra-label", "blank-label", "duplicate-label", "blank-header"}
_ROW_ERRORS = {"extra-cell", "missing-cell", "blank-row"}
_CELL_ERRORS = {"type-error", "constraint-error", "unique-error"}
_DESCRIPTOR_ERRORS = {"package-error", "resource-error", "schema-error", "field-error", "dialect-error", "metadata-error"}


class UnreadableBundleError(Exception):
    """The path does not exist or cannot be read (CLI exit code 2)."""


def _raise_csv_field_limit() -> None:
    # Document texts can exceed the csv module's default 128 KiB field limit.
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 10


_raise_csv_field_limit()


# --------------------------------------------------------------------------- input


@dataclass
class _Bundle:
    root: Path
    descriptor: Path
    hint: str | None = None  # explains a missing descriptor, e.g. an enclosing folder in a zip


@contextlib.contextmanager
def _open_bundle(path: str | Path) -> Iterator[_Bundle]:
    p = Path(path)
    try:
        if not p.exists():
            raise UnreadableBundleError(f"{path}: no such file or folder")
        is_dir = p.is_dir()
        is_zip = not is_dir and zipfile.is_zipfile(p)
        if not is_dir and not is_zip:
            with open(p, "rb"):
                pass
    except OSError as e:
        raise UnreadableBundleError(f"{path}: {e}") from e
    if is_dir:
        yield _Bundle(p, p / "datapackage.json")
        return
    if not is_zip:
        # A descriptor given directly; the bundle root is its folder.
        yield _Bundle(p.parent, p)
        return

    with tempfile.TemporaryDirectory(prefix="snapshot-validate-") as tmp:
        root = Path(tmp)
        try:
            with zipfile.ZipFile(p) as z:
                names = []
                for info in z.infolist():
                    name = info.filename
                    parts = PurePosixPath(name).parts
                    if name.startswith(("/", "\\")) or ".." in parts or "\\" in name or re.match(r"[A-Za-z]:", name):
                        continue  # never extract outside the temporary folder
                    z.extract(info, root)
                    names.append(name)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, RuntimeError) as e:
            raise UnreadableBundleError(f"{path}: cannot read the zip archive ({e})") from e
        hint = None
        if "datapackage.json" not in names:
            nested = [n for n in names if n.endswith("/datapackage.json") and n.count("/") == 1]
            if nested:
                folder = nested[0].split("/")[0]
                hint = (
                    f"datapackage.json is inside the folder {folder}/ of the archive; "
                    "zip the folder's contents, not the folder (section 3.1)"
                )
        yield _Bundle(root, root / "datapackage.json", hint)


# --------------------------------------------------------------------------- helpers


def _names(value: Any) -> list[str] | None:
    """Normalise a primaryKey / foreign key field list (string or list of strings)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return list(value)
    return None


def _norm_format(value: Any) -> Any:
    return None if value in (None, "default") else value


def _show(value: Any) -> str:
    """A descriptor value as it appears in JSON."""
    return json.dumps(value, ensure_ascii=False)


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


@dataclass
class _ForeignKey:
    fields: list[str]
    resource: str  # resolved: a self-reference is the resource's own name
    reference_fields: list[str]


@dataclass
class _ResourceInfo:
    name: str
    raw: dict[str, Any]
    spec: ResourceSpec | None  # None for an extra resource
    conventional: bool = False  # an optional resource the version defines (section 5.5)
    file_ok: bool = False  # declared at the expected path, and the file exists and is not empty
    fields: list[dict[str, Any]] | None = None  # declared fields, when well-formed
    foreign_keys: list[_ForeignKey] = field(default_factory=list)  # well-formed declared foreign keys
    types: dict[str, str] = field(default_factory=dict)  # effective type of each field

    @property
    def field_names(self) -> list[str]:
        return [f["name"] for f in self.fields or []]

    @property
    def path(self) -> str:
        return f"data/{self.name}.csv"

    @property
    def standard(self) -> bool:
        """One of the required resources of section 5."""
        return self.spec is not None and not self.conventional

    @property
    def key(self) -> str:
        """The field that identifies a row in issues: the primary key of section 5, else id."""
        return self.spec.primary_key[0] if self.spec else "id"

    def standard_field(self, name: str) -> FieldSpec | None:
        return self.spec.field(name) if self.spec else None


# --------------------------------------------------------------------------- validation


@dataclass
class _Link:
    """A link template of a report (section 4.4), checked against its resource's fields."""

    report: str  # the report's path
    resource: str
    template: str
    fields: tuple[str, ...]
    rows: int = 0  # rows with a value for every placeholder
    linked: int = 0  # those whose link leads to a file of the bundle


class _Validation:
    def __init__(self, bundle: _Bundle, display_path: str) -> None:
        self.bundle = bundle
        self.root = bundle.root
        self.display_path = display_path
        self.issues = IssueCollector()
        self.rules: Rules | None = None
        self.spec_version: str | None = None
        self.newer_minor = False
        self.resources: dict[str, _ResourceInfo] = {}
        self.declared_names: set[str] = set()
        # Results of the frictionless stage, used to avoid reporting a problem twice.
        self.flagged_cells: set[tuple[str, int, str]] = set()
        self.bad_header: set[str] = set()
        self.unreadable: set[str] = set()
        self.error_limit_reached = False
        # Results of the row stage.
        self.row_counts: dict[str, int] = {}
        self.doc_lengths: dict[str, int] = {}
        self.origins: dict[tuple[str, str], str] = {}
        self.actor_rows: dict[str, int] = {}
        self.actor_names: dict[str, str] = {}
        self.claim_rows: dict[str, int] = {}
        self.mapped_claims: set[str] = set()  # claim_id of each row of claim_map
        self.claimed_actors: set[str] = set()
        self.referenced_claims: set[str] = set()
        self.set_aside = 0
        self.claim_rejected = 0
        self.changed_docs: set[str] = set()
        # Reports (section 4.4): templates as listed, then the usable ones by resource.
        self.templates: list[tuple[str, str, Any]] = []
        self.links: dict[str, list[_Link]] = {}
        self.files: dict[str, bool] = {}
        # Sharing (section 4.6).
        self.unlabelled_fields: dict[str, list[str]] = {}
        self.file_entries: list[dict[str, Any]] = []

    # -- issue helpers

    def add(self, code: str, message: str, **kw: Any) -> None:
        self.issues.add(code, message, **kw)

    # -- stage 0: descriptor and version

    def run(self) -> None:
        desc = self._load_descriptor()
        if desc is None:
            return
        if not self._check_spec_version(desc):
            return
        self._check_package_properties(desc)
        self._check_snapshot_object(desc)
        self._check_resources(desc)
        self._check_link_templates()
        self._check_sharing()
        self._check_anchor(desc)
        self._check_bytes()
        effective = self._effective_descriptor(desc)
        self._run_frictionless(effective)
        self._check_rows()

    def _load_descriptor(self) -> dict[str, Any] | None:
        path = self.bundle.descriptor
        if not path.is_file():
            message = "datapackage.json is missing"
            if self.bundle.hint:
                message += f": {self.bundle.hint}"
            self.add("descriptor-invalid", message)
            return None
        try:
            desc = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            self.add("descriptor-invalid", f"{path.name} is not valid UTF-8 JSON: {e}")
            return None
        if not isinstance(desc, dict):
            self.add("descriptor-invalid", f"{path.name} is not a JSON object")
            return None
        return desc

    def _check_spec_version(self, desc: dict[str, Any]) -> bool:
        snapshot = desc.get("snapshot")
        if not isinstance(snapshot, dict):
            self.add("spec-version-unsupported", "the descriptor has no snapshot object, so no snapshot.spec_version")
            return False
        version = snapshot.get("spec_version")
        if not isinstance(version, str) or not SPEC_VERSION_RE.match(version):
            self.add(
                "spec-version-unsupported",
                f"snapshot.spec_version must be a MAJOR.MINOR.PATCH string, e.g. \"2.0.0\", not {_show(version)}",
            )
            return False
        major, minor, _ = (int(x) for x in version.split("."))
        rules = rules_for(major, minor)
        if rules is None:
            self.add(
                "spec-version-unsupported",
                f"spec_version {version}: major version {major} is not supported by this validator",
            )
            return False
        self.rules, self.spec_version = rules, version
        if minor > rules.minor:
            self.newer_minor = True
            self.add(
                "spec-version-newer-minor",
                f"spec_version {version} is newer than {rules.version}, the latest minor version this validator "
                "knows; unknown fields are treated as flex fields, unknown resources as extra resources, and "
                "unknown snapshot properties are ignored",
            )
        return True

    def _check_package_properties(self, desc: dict[str, Any]) -> None:
        bad = "descriptor-property-invalid"
        if desc.get("$schema") != DATA_PACKAGE_PROFILE:
            self.add(bad, f'"$schema" must be "{DATA_PACKAGE_PROFILE}", not {_show(desc.get("$schema"))}', kind="$schema")
        name = desc.get("name")
        if not isinstance(name, str) or not SLUG_RE.match(name):
            self.add(bad, f'"name" must be a corpus slug matching ^[a-z0-9][a-z0-9._-]*$, not {_show(name)}', kind="name")
        created = desc.get("created")
        if not (isinstance(created, str) and TIMESTAMP_RE.match(created) and _parses(created, TIMESTAMP_FORMAT)):
            self.add(bad, f'"created" must be a UTC timestamp written YYYY-MM-DDTHH:MM:SSZ, not {_show(created)}', kind="created")
        if not _nonempty_str(desc.get("title")):
            self.add("recommended-property-missing", 'the descriptor has no "title"', kind="title")

    def _check_snapshot_object(self, desc: dict[str, Any]) -> None:
        bad = "descriptor-property-invalid"
        snapshot = desc["snapshot"]
        producer = snapshot.get("producer")
        if not isinstance(producer, dict) or not _nonempty_str(producer.get("name")) or not _nonempty_str(producer.get("version")):
            self.add(bad, "snapshot.producer must be an object with a non-empty name and version", kind="producer")
        for key in ("statement_inference", "claim_inference"):
            value = snapshot.get(key)
            if value is None:
                self.add("recommended-property-missing", f"snapshot.{key}.description is missing", kind=key)
            elif not isinstance(value, dict):
                self.add(bad, f"snapshot.{key} must be an object", kind=key)
            elif "description" not in value or (isinstance(value["description"], str) and not value["description"].strip()):
                self.add("recommended-property-missing", f"snapshot.{key}.description is missing", kind=key)
            elif not isinstance(value["description"], str):
                self.add(bad, f"snapshot.{key}.description must be a string", kind=key)
        if "corpus_attributes" in snapshot:
            self._check_corpus_attributes(snapshot["corpus_attributes"])
        if "reports" in snapshot:
            self._check_reports(snapshot["reports"])
        if "revisions" in snapshot:
            self._check_revisions(snapshot["revisions"], desc.get("created"))
        if "files" in snapshot:
            self._check_files(snapshot["files"])
        assert self.rules is not None
        for key in snapshot:
            if key not in self.rules.snapshot_properties and not self.newer_minor:
                self.add(
                    bad,
                    f"snapshot.{key} is not a property of the snapshot object; producer-specific information "
                    "goes in snapshot.corpus_attributes (section 4.2)",
                    kind=f"snapshot.{key}",
                )

    def _check_corpus_attributes(self, attributes: Any) -> None:
        bad = "descriptor-property-invalid"
        if not isinstance(attributes, list):
            self.add(bad, "snapshot.corpus_attributes must be a list", kind="corpus_attributes")
            return
        seen: set[str] = set()
        unlabelled: list[str] = []
        for i, attr in enumerate(attributes):
            where = f"snapshot.corpus_attributes[{i}]"
            if not isinstance(attr, dict) or not {"name", "value", "description"} <= attr.keys():
                self.add(bad, f"{where} must be an object with name, value and description", kind=where)
                continue
            name = attr["name"]
            if not isinstance(name, str) or not FLEX_NAME_RE.match(name):
                self.add(bad, f"{where}: name must match ^[a-z][a-z0-9_]*$, not {_show(name)}", kind=where)
            elif name in seen:
                self.add(bad, f"{where}: name {_show(name)} is used twice", kind=where)
            else:
                seen.add(name)
            if not _nonempty_str(attr["description"]):
                self.add(bad, f"{where}: description must be a non-empty string", kind=where)
            if self.rules is not None and self.rules.purpose and "purpose" in attr and attr["purpose"] not in PURPOSES:
                self.add(bad, f"{where}: purpose must be analysis or method, not {_show(attr['purpose'])}", kind=f"{where}.purpose")
            if "sharing" not in attr:
                unlabelled.append(str(name))
            elif attr["sharing"] not in LABELS:
                self.add("sharing-invalid", f"{where}: sharing must be public or restricted, not {_show(attr['sharing'])}", kind=where)
        if unlabelled:
            self.add("sharing-undeclared", f"corpus attributes with no sharing label count as restricted: {', '.join(unlabelled)}",
                     kind="corpus_attributes", count=len(unlabelled))

    # -- reports (section 4.4)

    def _is_file(self, path: str) -> bool:
        if path not in self.files:
            self.files[path] = (self.root / path).is_file()
        return self.files[path]

    def _report_path_problem(self, path: str, *, must_exist: bool = True) -> str | None:
        """Why path is not a file under reports/ as section 4.4 requires, or None."""
        if "\\" in path:
            return "the path uses backslashes; use /"
        segments = path.split("/")
        if segments[0] != REPORTS_FOLDER or len(segments) < 2:
            return f"the path does not start with {REPORTS_FOLDER}/"
        if any(s in ("", ".", "..") for s in segments):
            return "the path has empty, . or .. segments"
        if must_exist and not self._is_file(path):
            return "the path points to a file absent from the bundle"
        return None

    def _check_reports(self, reports: Any) -> None:
        bad = "report-invalid"
        if not isinstance(reports, list):
            self.add(bad, "snapshot.reports must be a list", kind="list")
            return
        for i, entry in enumerate(reports):
            where = f"snapshot.reports[{i}]"
            if not isinstance(entry, dict):
                self.add(bad, f"{where} must be an object", kind=where)
                continue
            for key in ("path", "step", "description", "mediatype"):
                if not _nonempty_str(entry.get(key)):
                    self.add(bad, f"{where}: {key} must be a non-empty string", kind=f"{where}.{key}")
            path = entry.get("path")
            if _nonempty_str(path):
                problem = self._report_path_problem(path)
                if problem:
                    self.add(bad, f"{where}: {problem} (found {path!r})", kind=f"{where}.path")
            links = entry.get("links")
            if links is None:
                continue
            if not isinstance(links, dict) or not all(isinstance(t, str) for t in links.values()):
                self.add(bad, f"{where}: links must be an object from resource names to template strings", kind=f"{where}.links")
                continue
            for resource, template in links.items():
                self.templates.append((path if isinstance(path, str) else where, resource, template))
        if reports and not self._is_file(REPORTS_INDEX):
            self.add(bad, f"{REPORTS_INDEX} is missing, though snapshot.reports lists reports", kind="index")

    def _check_link_templates(self) -> None:
        bad = "report-link-invalid"
        for report, resource, template in self.templates:
            where = f"{report}, link of {resource}"
            info = self.resources.get(resource)
            if info is None:
                self.add(bad, f"{where}: {resource!r} is not a declared resource", kind=f"{where}.resource")
                continue
            names = PLACEHOLDER_RE.findall(template)
            rest = PLACEHOLDER_RE.sub("x", template)
            unknown = [n for n in names if n not in info.field_names]
            if unknown:
                self.add(bad, f"{where}: {template!r} names fields {resource} does not declare: {', '.join(unknown)}",
                         resource=resource, kind=f"{where}.fields")
                continue
            if "{" in rest or "}" in rest:
                problem = "a brace stands outside a placeholder"
            elif SCHEME_RE.match(rest):
                problem = "it carries a scheme"
            elif "?" in rest:
                problem = "it carries a query"
            elif "\\" in rest:
                problem = "it carries a backslash"
            else:
                problem = self._report_path_problem(unquote(rest.split("#", 1)[0]), must_exist=False)
            if problem:
                self.add(bad, f"{where}: {problem} (found {template!r})", resource=resource, kind=f"{where}.form")
                continue
            self.links.setdefault(resource, []).append(_Link(report, resource, template, tuple(names)))

    def _check_row_link(self, info: _ResourceInfo, rn: int, row: dict[str, str | None], link: _Link) -> None:
        values = {}
        for name in link.fields:
            value = self._ok(info, rn, row, name)
            if value is None:
                return  # a null value: the row has no link
            values[name] = quote(value, safe="")
        href = PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], link.template)
        link.rows += 1
        path = unquote(href.split("#", 1)[0])
        problem = self._report_path_problem(path, must_exist=False)
        if not problem:
            # A link that leads to no file is no link: a report need not show every row (section 4.4).
            link.linked += self._is_file(path)
            return
        self.add(
            "report-link-invalid",
            f"{link.report}, link of {link.resource}: {problem} (found {href!r})",
            resource=info.name,
            kind=f"{link.report}|{link.template}|{problem}",
            row_id=row.get(info.key),
            row_number=rn,
        )

    # -- topic anchor (section 6.3)

    def _check_anchor(self, desc: dict[str, Any]) -> None:
        articulated = [name for name in ("inferred_statements", "inferred_claims")
                       if name in self.resources and "articulation" in self.resources[name].field_names]
        if not articulated:
            return
        attributes = desc["snapshot"].get("corpus_attributes")
        anchor = next((a.get("value") for a in attributes if isinstance(a, dict) and a.get("name") == "topic_anchor"), None) \
            if isinstance(attributes, list) else None
        if not _nonempty_str(anchor):
            self.add("articulation-without-anchor",
                     f"{' and '.join(articulated)} declare articulation, which refers to the topic anchor, but "
                     "snapshot.corpus_attributes has no topic_anchor with a non-empty string value (section 6.3)",
                     kind="anchor")

    # -- sharing (section 4.6)

    def _check_files(self, entries: Any) -> None:
        bad = "sharing-invalid"
        if not isinstance(entries, list):
            self.add(bad, "snapshot.files must be a list", kind="files")
            return
        for i, entry in enumerate(entries):
            where = f"snapshot.files[{i}]"
            if not isinstance(entry, dict):
                self.add(bad, f"{where} must be an object with a path and a sharing label", kind=where)
                continue
            path, label = entry.get("path"), entry.get("sharing")
            problem = None
            if not _nonempty_str(path):
                problem = "path must be a non-empty string"
            elif "\\" in path:
                problem = "the path uses backslashes; use /"
            elif any(s in ("", ".", "..") for s in (path[:-1] if path.endswith("/") else path).split("/")):
                problem = "the path has empty, . or .. segments"
            if problem:
                self.add(bad, f"{where}: {problem} (found {_show(path)})", kind=f"{where}.path")
            if label not in LABELS:
                self.add(bad, f"{where}: sharing must be public or restricted, not {_show(label)}", kind=f"{where}.sharing")
            if not problem and label in LABELS:
                self.file_entries.append(entry)

    def _check_sharing(self) -> None:
        for resource, names in self.unlabelled_fields.items():
            self.add("sharing-undeclared", f"fields with no sharing label count as restricted: {', '.join(names)}",
                     resource=resource, kind="fields", count=len(names))
        skip = {"datapackage.json"} | {info.path for info in self.resources.values()}
        unlabelled = []
        for f in sorted(self.root.rglob("*")):
            if not f.is_file():
                continue
            path = f.relative_to(self.root).as_posix()
            if path in skip or not counted(path):
                continue
            if file_label(self.file_entries, path) is None:
                unlabelled.append(path)
        if unlabelled:
            shown = ", ".join(unlabelled[:5]) + (f" and {len(unlabelled) - 5} more" if len(unlabelled) > 5 else "")
            self.add("sharing-undeclared", f"files with no sharing label in snapshot.files count as restricted: {shown}",
                     kind="files", count=len(unlabelled))

    # -- revisions (section 4.5)

    def _revision_item_problem(self, item: Any) -> str | None:
        if not isinstance(item, str) or not item:
            return "an item must be a non-empty string"
        if item.startswith(f"{REPORTS_FOLDER}/"):
            if item == f"{REPORTS_FOLDER}/":
                return None
            return self._report_path_problem(item[:-1] if item.endswith("/") else item, must_exist=False)
        if not REVISION_ITEM_RE.match(item):
            return f"{item!r} is not a resource name, a resource.field or a path under {REPORTS_FOLDER}/"
        return None

    def _check_revisions(self, revisions: Any, created: Any) -> None:
        bad = "revision-invalid"
        if not isinstance(revisions, list):
            self.add(bad, "snapshot.revisions must be a list", kind="list")
            return
        valid: list[dict[str, Any]] = []
        previous = created if isinstance(created, str) and TIMESTAMP_RE.match(created) else None
        for i, entry in enumerate(revisions):
            where = f"snapshot.revisions[{i}]"
            if not isinstance(entry, dict):
                self.add(bad, f"{where} must be an object", kind=where)
                continue
            problems = []
            number = entry.get("revision")
            if not isinstance(number, int) or isinstance(number, bool) or number != i + 1:
                problems.append(f"revision must be {i + 1}, the entry's place in the list, not {_show(number)}")
            at = entry.get("at")
            if not (isinstance(at, str) and TIMESTAMP_RE.match(at) and _parses(at, TIMESTAMP_FORMAT)):
                problems.append(f"at must be a UTC timestamp written YYYY-MM-DDTHH:MM:SSZ, not {_show(at)}")
            elif previous is not None and at < previous:
                problems.append(f"at ({at}) is earlier than {'created' if i == 0 else 'the previous revision'} ({previous})")
            else:
                previous = at
            tool = entry.get("tool")
            if not isinstance(tool, dict) or not _nonempty_str(tool.get("name")):
                problems.append("tool must be an object with a non-empty name")
            elif tool["name"] != "manual" and not _nonempty_str(tool.get("version")):
                problems.append(f"tool {tool['name']!r} has no version (only a manual revision may have none)")
            if not _nonempty_str(entry.get("description")):
                problems.append("description must be a non-empty string")
            for key in ("writes", "reads"):
                items = entry.get(key)
                if not isinstance(items, list) or (key == "writes" and not items):
                    problems.append(f"{key} must be a {'non-empty ' if key == 'writes' else ''}list")
                    continue
                problems += [f"{key}: {p}" for p in map(self._revision_item_problem, items) if p]
            for problem in problems:
                self.add(bad, f"{where}: {problem}", kind=f"{where}: {problem.split(' ')[0]}")
            if not problems:
                valid.append(entry)
        if len(valid) == len(revisions):
            self._check_stale(valid)

    @staticmethod
    def _overlap(a: str, b: str) -> bool:
        return _covers(a, b) or _covers(b, a)

    def _check_stale(self, revisions: list[dict[str, Any]]) -> None:
        for i, rev in enumerate(revisions):
            for j in range(i + 1, len(revisions)):
                changed = [w for w in revisions[j]["writes"] if any(self._overlap(w, r) for r in rev["reads"])]
                if not changed:
                    continue
                later = [x for k in range(j, len(revisions)) for x in revisions[k]["writes"]]
                if all(any(_covers(x, w) for x in later) for w in rev["writes"]):
                    continue
                n, m = rev["revision"], revisions[j]["revision"]
                self.add(
                    "layer-stale",
                    f"revision {n} ({rev['tool']['name']}) may be out of date: revision {m} writes {changed[0]!r}, "
                    f"which revision {n} read, and nothing since writes again all that revision {n} wrote",
                    kind=f"{n}-{m}",
                )
                break

    # -- stage 1: resources, schemas and fields

    def _check_resources(self, desc: dict[str, Any]) -> None:
        assert self.rules is not None
        resources = desc.get("resources")
        if not isinstance(resources, list):
            self.add("descriptor-invalid", '"resources" must be a list of resource objects')
            resources = []
        for i, raw in enumerate(resources):
            if not isinstance(raw, dict) or not _nonempty_str(raw.get("name")):
                self.add("resource-definition-invalid", f"resources[{i}] must be an object with a name", kind=f"#{i}")
                continue
            name = raw["name"]
            if name in self.resources:
                self.add("resource-definition-invalid", f"resource name {_show(name)} is used twice", resource=name, kind="duplicate")
                continue
            conventional = self.rules.conventional_resources.get(name)
            info = _ResourceInfo(name, raw, self.rules.resources.get(name) or conventional, conventional=conventional is not None)
            self.resources[name] = info
            self._check_resource(info)
        for spec in self.rules.resources.values():
            if spec.name not in self.resources:
                self.add("resource-missing", f"the standard resource {spec.name} is not declared", resource=spec.name)

    def _check_resource(self, info: _ResourceInfo) -> None:
        raw, name = info.raw, info.name
        bad = "resource-definition-invalid"
        for key, expected in (("type", "table"), ("format", "csv"), ("mediatype", "text/csv")):
            if raw.get(key) != expected:
                self.add(bad, f'"{key}" must be "{expected}", not {_show(raw.get(key))}', resource=name, kind=key)
        encoding = raw.get("encoding")
        if not (isinstance(encoding, str) and encoding.lower() == "utf-8"):
            self.add(bad, f'"encoding" must be "utf-8", not {_show(encoding)}', resource=name, kind="encoding")
        if "dialect" in raw:
            self.add(bad, 'resources declare no "dialect"; the CSV dialect is fixed by section 3.2', resource=name, kind="dialect")
        if self.rules is not None and self.rules.resource_descriptions and not _nonempty_str(raw.get("description")):
            self.add("recommended-property-missing", "the resource has no description: what one row is, and how it relates "
                     "to the other tables (section 4.3)", resource=name, kind="description")
        if "sharing" in raw:
            if info.standard:
                self.add("sharing-invalid", "a standard resource carries no sharing label; its fields are labelled one by one",
                         resource=name, kind="standard")
            elif raw["sharing"] not in LABELS:
                self.add("sharing-invalid", f"sharing must be public or restricted, not {_show(raw['sharing'])}", resource=name, kind="value")
        if self.rules is not None and self.rules.purpose and "purpose" in raw:
            if info.standard:
                self.add(bad, "a standard resource carries no purpose; its fields have theirs in section 5", resource=name, kind="purpose")
            elif raw["purpose"] not in PURPOSES:
                self.add(bad, f"purpose must be analysis or method, not {_show(raw['purpose'])}", resource=name, kind="purpose")

        # Path and file.
        path = raw.get("path")
        if path != info.path:
            code = "resource-missing" if info.standard else bad
            self.add(code, f"must be stored at {info.path}, not declared with path {_show(path)}", resource=name, kind="path")
        elif not (self.root / path).is_file():
            code = "resource-missing" if info.standard else bad
            self.add(code, f"the file {path} is absent from the bundle", resource=name, kind="path")
        else:
            info.file_ok = True

        # Schema.
        schema = raw.get("schema")
        if not isinstance(schema, dict):
            self.add(bad, "the schema must be written inline as an object, not referenced by URL or path", resource=name, kind="schema")
            info.file_ok = False
            return
        for option in FORBIDDEN_SCHEMA_OPTIONS:
            if option in schema:
                self.add(bad, f'schemas declare no "{option}" (section 3.2)', resource=name, kind=option)
        fields = schema.get("fields")
        if not isinstance(fields, list) or not all(isinstance(f, dict) and _nonempty_str(f.get("name")) for f in fields):
            self.add(bad, "schema.fields must be a list of field objects, each with a name", resource=name, kind="fields")
            info.file_ok = False
            return
        info.fields = fields
        for f in fields:
            self._check_field(info, f)
        if info.spec:
            self._check_required_fields(info)
        self._check_keys(info, schema)

    def _check_field(self, info: _ResourceInfo, f: dict[str, Any]) -> None:
        name, resource = f["name"], info.name
        loc = {"resource": resource, "field": name}
        if not _nonempty_str(f.get("description")):
            self.add("field-undocumented", "the field has no non-empty description", **loc)
        for option in FORBIDDEN_FIELD_OPTIONS:
            if option in f:
                self.add("field-definition-invalid", f'fields declare no "{option}" (section 3.2)', kind=option, **loc)
        if "sharing" in f and f["sharing"] not in LABELS:
            self.add("sharing-invalid", f"sharing must be public or restricted, not {_show(f['sharing'])}", kind="value", **loc)
        elif field_label(info.raw, f, standard=info.standard) is None:
            self.unlabelled_fields.setdefault(resource, []).append(name)
        if self.rules is not None and self.rules.purpose and "purpose" in f and f["purpose"] not in PURPOSES:
            self.add("field-definition-invalid", f"purpose must be analysis or method, not {_show(f['purpose'])}", kind="purpose", **loc)
        spec = info.standard_field(name)
        declared_type = f.get("type")
        if spec is not None:
            self._check_standard_field(info, f, spec)
            single = spec.types[0] if len(spec.types) == 1 else None
            info.types[name] = single or (declared_type if declared_type in spec.types else "any")
            return
        # A flex field, or a field of an extra resource.
        if not FLEX_NAME_RE.match(name):
            self.add("flex-name-style", f"the flex field name {_show(name)} does not match ^[a-z][a-z0-9_]*$", **loc)
        if declared_type is None:
            self.add("field-definition-invalid", "the field declares no type", kind="type", **loc)
        elif declared_type not in TABLE_SCHEMA_TYPES:
            self.add("field-definition-invalid", f"{_show(declared_type)} is not a Table Schema type", kind="type", **loc)
        elif declared_type == "datetime" and f.get("format") != TIMESTAMP_FORMAT:
            self.add("field-definition-invalid", f'datetime fields declare "format": "{TIMESTAMP_FORMAT}" (section 3.3)', kind="format", **loc)
        elif declared_type == "date" and _norm_format(f.get("format")) is not None:
            self.add("field-definition-invalid", "date fields declare no format, or \"default\" (section 3.3)", kind="format", **loc)
        info.types[name] = declared_type if declared_type in TABLE_SCHEMA_TYPES else "any"

    def _check_standard_field(self, info: _ResourceInfo, f: dict[str, Any], spec: FieldSpec) -> None:
        loc = {"resource": info.name, "field": spec.name}
        mismatch = "field-definition-mismatch"
        declared_type = f.get("type")
        if declared_type not in spec.types:
            expected = " or ".join(f'"{t}"' for t in spec.types)
            self.add(mismatch, f"the type must be {expected}, not {_show(declared_type)}", kind="type", **loc)
        expected_format = spec.expected_format(declared_type if declared_type in spec.types else spec.types[0])
        if _norm_format(f.get("format")) != expected_format:
            wanted = f'"format": "{expected_format}"' if expected_format else "no format"
            self.add(mismatch, f"the field must declare {wanted}, not {_show(f.get('format'))}", kind="format", **loc)
        if spec.purpose is not None and f.get("purpose", spec.purpose) in PURPOSES and f.get("purpose", spec.purpose) != spec.purpose:
            self.add(mismatch, f"the purpose of {spec.name} is {spec.purpose} (section 5), not {f['purpose']}", kind="purpose", **loc)
        constraints = f.get("constraints", {})
        if not isinstance(constraints, dict):
            self.add(mismatch, "constraints must be an object", kind="constraints", **loc)
            return
        if not spec.nullable and constraints.get("required") is not True:
            self.add(mismatch, 'the field must declare "constraints": {"required": true}', kind="required", **loc)
        if spec.minimum is not None:
            value = constraints.get("minimum")
            if isinstance(value, bool) or value != spec.minimum:
                self.add(mismatch, f'the field must declare the constraint "minimum": {spec.minimum}', kind="minimum", **loc)

        if spec.enum is not None:
            value = constraints.get("enum")
            if not (isinstance(value, list) and len(value) == len(spec.enum) and set(value) == set(spec.enum)):
                self.add(mismatch, f'the field must declare the constraint "enum": {json.dumps(list(spec.enum))}', kind="enum", **loc)

    def _check_required_fields(self, info: _ResourceInfo) -> None:
        assert info.spec is not None and self.rules is not None
        declared = set(info.field_names)
        for spec in info.spec.fields:
            if spec.required and spec.name not in declared:
                self.add("field-missing", f"the required field {spec.name} is not declared", resource=info.name, field=spec.name)
        for resource, a, b in self.rules.paired_fields:
            if resource == info.name and (a in declared) != (b in declared):
                present, absent = (a, b) if a in declared else (b, a)
                self.add(
                    "field-missing",
                    f"{present} is declared without {absent}; they are declared together or not at all",
                    resource=info.name,
                    field=absent,
                )

    def _check_keys(self, info: _ResourceInfo, schema: dict[str, Any]) -> None:
        mismatch = "key-definition-mismatch"
        raw_fks = schema.get("foreignKeys", [])
        if not isinstance(raw_fks, list):
            self.add("resource-definition-invalid", "foreignKeys must be a list", resource=info.name, kind="foreignKeys")
            raw_fks = []
        for i, fk in enumerate(raw_fks):
            ref = fk.get("reference") if isinstance(fk, dict) else None
            fields = _names(fk.get("fields")) if isinstance(fk, dict) else None
            ref_fields = _names(ref.get("fields")) if isinstance(ref, dict) else None
            ref_resource = ref.get("resource", "") if isinstance(ref, dict) else None
            if fields is None or ref_fields is None or not isinstance(ref_resource, str) or len(fields) != len(ref_fields):
                self.add("resource-definition-invalid", f"foreignKeys[{i}] is malformed", resource=info.name, kind=f"fk{i}")
                continue
            info.foreign_keys.append(_ForeignKey(fields, ref_resource or info.name, ref_fields))

        if info.spec is None:
            return
        primary_key = _names(schema.get("primaryKey"))
        if primary_key != list(info.spec.primary_key):
            self.add(
                mismatch,
                f'the primary key must be {json.dumps(list(info.spec.primary_key))}, not {json.dumps(schema.get("primaryKey"))}',
                resource=info.name,
                kind="primaryKey",
            )
        for spec_fk in info.spec.foreign_keys:
            if not any(
                fk.fields == [spec_fk.field] and fk.resource == spec_fk.resource and fk.reference_fields == [spec_fk.reference_field]
                for fk in info.foreign_keys
            ):
                self.add(
                    mismatch,
                    f"the foreign key {spec_fk.field} → {spec_fk.resource}.{spec_fk.reference_field} is not declared",
                    resource=info.name,
                    field=spec_fk.field,
                )
        for fk in info.foreign_keys:
            if any(info.standard_field(f) for f in fk.fields) and not self._is_spec_fk(info.spec, fk):
                self.add(
                    mismatch,
                    f"the foreign key {', '.join(fk.fields)} → {fk.resource}.{', '.join(fk.reference_fields)} uses a "
                    "standard field but is not one of section 5; only flex fields carry further foreign keys",
                    resource=info.name,
                    field=", ".join(fk.fields),
                )

    @staticmethod
    def _is_spec_fk(spec: ResourceSpec, fk: _ForeignKey) -> bool:
        return any(
            fk.fields == [s.field] and fk.resource == s.resource and fk.reference_fields == [s.reference_field]
            for s in spec.foreign_keys
        )

    # -- stage 2: raw bytes

    def _check_bytes(self) -> None:
        for info in self.resources.values():
            if info.file_ok:
                self._check_file_bytes(info)

    def _check_file_bytes(self, info: _ResourceInfo) -> None:
        bad = "csv-format-invalid"
        path = self.root / info.path
        loc = {"resource": info.name}
        has_cr = False
        last = b""
        with open(path, "rb") as fh:
            first = fh.read(3)
            if not first:
                self.add(bad, "the file is empty; it has no header row", kind="empty", **loc)
                info.file_ok = False
                return
            if first == b"\xef\xbb\xbf":
                self.add(bad, "the file starts with a UTF-8 byte order mark", kind="bom", **loc)
            fh.seek(0)
            decoder = codecs.getincrementaldecoder("utf-8")()
            offset = 0
            while chunk := fh.read(1 << 20):
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError as e:
                    self.add(bad, f"the file is not valid UTF-8 (invalid byte at offset {offset + e.start})", kind="utf-8", **loc)
                    info.file_ok = False  # frictionless and the row checks would only add noise
                    return
                offset += len(chunk)
                has_cr = has_cr or b"\r" in chunk
                last = chunk[-1:]
            try:
                decoder.decode(b"", final=True)
            except UnicodeDecodeError:
                self.add(bad, "the file is not valid UTF-8 (it ends in the middle of a character)", kind="utf-8", **loc)
                info.file_ok = False
                return
        if last != b"\n":
            self.add(bad, "the last record does not end with \\n", kind="eof", **loc)
        if has_cr:
            self._scan_carriage_returns(info, path.read_bytes())

    def _scan_carriage_returns(self, info: _ResourceInfo, data: bytes) -> None:
        """Find \\r outside quoted fields: records must end with \\n alone."""
        in_quotes = False
        row = 1
        for m in re.finditer(rb'["\r\n]', data):
            c = m.group()
            if c == b'"':
                in_quotes = not in_quotes
            elif in_quotes:
                continue
            elif c == b"\n":
                row += 1
            elif data[m.end() : m.end() + 1] == b"\n":
                self.add("csv-format-invalid", "records end with \\r\\n instead of \\n", resource=info.name, kind="crlf", row_number=row)
            else:
                self.add("csv-format-invalid", "a \\r appears outside quoted fields", resource=info.name, kind="cr", row_number=row)

    # -- stage 3: frictionless

    def _usable(self) -> dict[str, _ResourceInfo]:
        return {n: i for n, i in self.resources.items() if i.file_ok and i.fields is not None}

    def _effective_descriptor(self, desc: dict[str, Any]) -> dict[str, Any]:
        """The descriptor frictionless validates: the declared one, made to follow sections 3 and 5."""
        usable = self._usable()
        effective: dict[str, Any] = {
            k: v for k, v in desc.items() if k not in ("$schema", "name", "created", "snapshot", "resources")
        }
        effective["$schema"] = DATA_PACKAGE_PROFILE
        effective["resources"] = []
        for info in usable.values():
            effective["resources"].append(self._effective_resource(info, usable))
        return effective

    def _effective_resource(self, info: _ResourceInfo, usable: dict[str, _ResourceInfo]) -> dict[str, Any]:
        raw = info.raw
        resource = {
            k: v
            for k, v in raw.items()
            if k not in ("dialect", "encoding", "format", "mediatype", "type", "schema", "path", "data")
        }
        resource.update(
            {
                "path": info.path,
                "type": "table",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                # Without a dialect, frictionless sniffs the delimiter and would accept a semicolon file.
                "dialect": {"delimiter": ",", "quoteChar": '"', "doubleQuote": True, "header": True},
            }
        )
        schema = {
            k: v
            for k, v in raw["schema"].items()
            if k not in (*FORBIDDEN_SCHEMA_OPTIONS, "fields", "primaryKey", "foreignKeys")
        }
        fields = []
        for f in info.fields or []:
            g = {k: v for k, v in f.items() if k not in FORBIDDEN_FIELD_OPTIONS}
            ftype = info.types.get(f["name"], "any")
            g["type"] = ftype
            g.pop("format", None)
            spec = info.standard_field(f["name"])
            if ftype == "datetime":
                g["format"] = TIMESTAMP_FORMAT
            elif spec is not None and spec.format:
                g["format"] = spec.format
            elif spec is None and _norm_format(f.get("format")) is not None and ftype != "date":
                g["format"] = f["format"]
            if spec is not None:
                constraints = dict(f["constraints"]) if isinstance(f.get("constraints"), dict) else {}
                if not spec.nullable:
                    constraints["required"] = True
                if spec.minimum is not None:
                    constraints["minimum"] = spec.minimum
                if spec.enum is not None:
                    constraints["enum"] = list(spec.enum)
                if constraints:
                    g["constraints"] = constraints
                else:
                    g.pop("constraints", None)
            fields.append(g)
        schema["fields"] = fields

        names = set(info.field_names)
        if info.spec is not None:
            if set(info.spec.primary_key) <= names:
                schema["primaryKey"] = list(info.spec.primary_key)
            imposed = [_ForeignKey([s.field], s.resource, [s.reference_field]) for s in info.spec.foreign_keys]
            declared = [fk for fk in info.foreign_keys if not any(info.standard_field(f) for f in fk.fields)]
        else:
            primary_key = _names(raw["schema"].get("primaryKey"))
            if primary_key and set(primary_key) <= names:
                schema["primaryKey"] = primary_key
            imposed, declared = [], list(info.foreign_keys)
        foreign_keys = []
        for fk in imposed + declared:
            target = usable.get(fk.resource)
            if fk in declared and fk.resource not in self.resources and fk.resource != info.name:
                self.add(
                    "resource-definition-invalid",
                    f"a foreign key references the undeclared resource {_show(fk.resource)}",
                    resource=info.name,
                    kind=f"fk-{fk.resource}",
                )
                continue
            if target is None or not set(fk.fields) <= names or not set(fk.reference_fields) <= set(target.field_names):
                continue  # the referenced resource or fields are already reported as broken
            foreign_keys.append(
                {
                    "fields": fk.fields,
                    "reference": {"resource": "" if fk.resource == info.name else fk.resource, "fields": fk.reference_fields},
                }
            )
        if foreign_keys:
            schema["foreignKeys"] = foreign_keys
        resource["schema"] = schema
        return resource

    def _run_frictionless(self, effective: dict[str, Any]) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from frictionless import FrictionlessException, Package, Resource

            # Resources whose definition frictionless rejects are left out of the data validation.
            kept = []
            for resource in effective["resources"]:
                errors = _metadata_errors(Resource, resource, FrictionlessException)
                for e in errors:
                    self.add("descriptor-invalid", f"frictionless {e.type}: {e.note}", resource=resource["name"], kind=e.note)
                if errors:
                    self.unreadable.add(resource["name"])
                else:
                    kept.append(resource)
            dropped = {r["name"] for r in effective["resources"]} - {r["name"] for r in kept}
            for resource in kept:
                fks = resource["schema"].get("foreignKeys")
                if fks:
                    resource["schema"]["foreignKeys"] = [fk for fk in fks if fk["reference"]["resource"] not in dropped]
            effective["resources"] = kept

            errors = _metadata_errors(Package, effective, FrictionlessException)
            for e in errors:
                self.add("descriptor-invalid", f"frictionless {e.type}: {e.note}", kind=e.note)
            if errors:
                self.unreadable.update(r["name"] for r in kept)
                return
            try:
                package = Package(effective, basepath=str(self.root))
                report = package.validate(limit_errors=FRICTIONLESS_ERROR_LIMIT)
            except FrictionlessException as ex:
                for e in getattr(ex, "reasons", None) or [ex.error]:
                    self.add("descriptor-invalid", f"frictionless {e.type}: {e.note}", kind=e.note)
                self.unreadable.update(r["name"] for r in kept)
                return

        for e in report.errors:
            self.add("descriptor-invalid", f"frictionless {e.type}: {e.note}", kind=e.note)
        self._map_frictionless_errors(report)

    def _map_frictionless_errors(self, report: Any) -> None:
        tasks = list(report.tasks)
        undecodable: set[str] = set()
        for task in tasks:
            if any("error limit" in w for w in task.warnings):
                self.error_limit_reached = True
            if any(e.type in _HEADER_ERRORS for e in task.errors):
                self.bad_header.add(task.name)
            if any(e.type == "encoding-error" for e in task.errors):
                undecodable.add(task.name)
        unreliable = self.bad_header | undecodable

        for task in tasks:
            name = task.name
            info = self.resources.get(name)
            names = info.field_names if info else []
            id_index = names.index(info.key) if info.key in names else None
            blank_rows = {e.row_number for e in task.errors if e.type == "blank-row"}
            missing = {(e.row_number, e.field_name) for e in task.errors if e.type == "missing-cell"}

            def row_id(e: Any) -> str | None:
                cells = getattr(e, "cells", None)
                if id_index is not None and cells and id_index < len(cells) and cells[id_index] not in (None, ""):
                    return str(cells[id_index])
                return None

            for e in task.errors:
                t = e.type
                rn = getattr(e, "row_number", None)
                if t in _HEADER_ERRORS:
                    self.add(
                        "header-mismatch",
                        f"the CSV header differs from the declared fields (frictionless {t}: {e.note})",
                        resource=name,
                        field=getattr(e, "field_name", None),
                        kind=t,
                    )
                    continue
                if t == "encoding-error":
                    self.add("csv-format-invalid", f"the file is not valid UTF-8: {e.note}", resource=name, kind="encoding")
                    self.unreadable.add(name)
                    continue
                if t in _DESCRIPTOR_ERRORS:
                    self.add("descriptor-invalid", f"frictionless {t}: {e.note}", resource=name, kind=e.note)
                    continue
                if not hasattr(e, "row_number"):
                    self.add("table-invalid", f"frictionless {t}: {e.note}", resource=name, kind=t)
                    continue
                # Row-level errors are unreliable when the header does not match.
                if name in self.bad_header:
                    continue
                if t == "foreign-key" and (e.reference_name or name) in unreliable:
                    continue
                if t != "blank-row" and rn in blank_rows:
                    continue
                if t in _ROW_ERRORS:
                    what = {
                        "extra-cell": "the row has more cells than the header",
                        "missing-cell": "the row has fewer cells than the header",
                        "blank-row": "the row is blank",
                    }[t]
                    self.add("row-invalid", what, resource=name, kind=t, row_id=row_id(e), row_number=rn)
                elif t in _CELL_ERRORS:
                    fname = e.field_name
                    if (rn, fname) in missing:
                        continue
                    self.flagged_cells.add((name, rn, fname))
                    self.add(
                        "cell-invalid",
                        _cell_message(t, e.note),
                        resource=name,
                        field=fname,
                        kind=f"{t}:{e.note}",
                        row_id=row_id(e),
                        row_number=rn,
                    )
                elif t == "primary-key":
                    if (rn, "id") in missing:
                        continue
                    self.add("duplicate-id", "the id appears more than once in the resource", resource=name, field="id", row_id=row_id(e), row_number=rn)
                elif t == "foreign-key":
                    fields = ", ".join(e.field_names)
                    target = e.reference_name or name
                    self.add(
                        "dangling-reference",
                        f"{fields} points to no row of {target} ({', '.join(e.reference_field_names)})",
                        resource=name,
                        field=fields,
                        kind=target,
                        row_id=row_id(e),
                        row_number=rn,
                    )
                else:
                    self.add("table-invalid", f"frictionless {t}: {e.note}", resource=name, kind=t, row_id=row_id(e), row_number=rn)

    # -- stage 4: custom row checks

    def _rows(self, info: _ResourceInfo) -> Iterator[tuple[int, dict[str, str | None] | None]]:
        """Yield (row number, cells by field name), or (row number, None) for a malformed row."""
        names = info.field_names
        try:
            with open(self.root / info.path, encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, None)
                if header != names:
                    if info.name not in self.bad_header:
                        self.add(
                            "header-mismatch",
                            f"the CSV header {_show(header)} differs from the declared fields {_show(names)}",
                            resource=info.name,
                            kind="csv-module",
                        )
                    self.unreadable.add(info.name)
                    return
                for rn, row in enumerate(reader, start=2):
                    if len(row) != len(names):
                        yield rn, None
                    else:
                        yield rn, {k: (v if v != "" else None) for k, v in zip(names, row)}
        except (UnicodeDecodeError, csv.Error, OSError):
            self.unreadable.add(info.name)

    def _check_rows(self) -> None:
        usable = self._usable()
        handlers = {
            "source_documents": self._document_row,
            "inferred_actors": self._actor_row,
            "inferred_claims": self._claim_row,
            "inferred_statements": self._statement_row,
            "claim_map": self._claim_map_row,
        }
        order = [n for n in handlers if n in usable] + [n for n in usable if n not in handlers]
        for name in order:
            info = usable[name]
            if name in self.bad_header or name in self.unreadable:
                continue
            forms = {f: t for f, t in info.types.items() if t in ("datetime", "date", "boolean")}
            handler = handlers.get(name) if info.spec else None
            count = 0
            for rn, row in self._rows(info):
                count += 1
                if row is None:
                    continue
                self._check_forms(info, rn, row, forms)
                if handler:
                    handler(info, rn, row)
                for link in self.links.get(name, ()):
                    self._check_row_link(info, rn, row, link)
            if name not in self.unreadable:
                self.row_counts[name] = count
        self._check_cross_references(usable)

    def _ok(self, info: _ResourceInfo, rn: int, row: dict[str, str | None], fname: str) -> str | None:
        """The raw value of a cell, or None when it is null or frictionless already flagged it."""
        if (info.name, rn, fname) in self.flagged_cells:
            return None
        return row.get(fname)

    def _check_forms(self, info: _ResourceInfo, rn: int, row: dict[str, str | None], forms: dict[str, str]) -> None:
        for fname, ftype in forms.items():
            value = self._ok(info, rn, row, fname)
            if value is None:
                continue
            if ftype == "datetime" and not TIMESTAMP_RE.match(value):
                message = f"timestamps are written exactly YYYY-MM-DDTHH:MM:SSZ, e.g. 2026-10-29T10:11:00Z (found {value!r})"
            elif ftype == "date" and not DATE_RE.match(value):
                message = f"dates are written exactly YYYY-MM-DD, e.g. 2026-10-29 (found {value!r})"
            elif ftype == "boolean" and value not in ("true", "false"):
                message = f"booleans are written true or false (found {value!r})"
            else:
                continue
            self.add("cell-invalid", message, resource=info.name, field=fname, kind=f"form-{ftype}", row_id=row.get(info.key), row_number=rn)

    def _document_row(self, info: _ResourceInfo, rn: int, row: dict[str, str | None]) -> None:
        doc_id = row.get("id")
        loc = {"resource": info.name, "row_id": doc_id, "row_number": rn}
        text = row.get("text")
        if text is not None:
            if doc_id is not None and doc_id not in self.doc_lengths:
                self.doc_lengths[doc_id] = len(text)
            if "\r" in text or not unicodedata.is_normalized("NFC", text):
                self.add("text-not-normalised", "the text is not in Unicode NFC, or contains \\r", field="text", **loc)
        system, origin = row.get("origin_system"), row.get("origin_id")
        if system is not None and origin is not None and doc_id is not None:
            first = self.origins.setdefault((system, origin), doc_id)
            if first != doc_id:
                self.add(
                    "duplicate-origin",
                    "several documents share the same (origin_system, origin_id)",
                    field="origin_id",
                    **loc,
                )
        if "published_at" in info.types and row.get("published_at") is None:
            self.add("published-at-missing", "some documents have no published_at", field="published_at", kind="null", **loc)

    def _actor_row(self, info: _ResourceInfo, rn: int, row: dict[str, str | None]) -> None:
        actor_id = row.get("id")
        if actor_id is None:
            return
        self.actor_rows.setdefault(actor_id, rn)
        name = row.get("canonical_name")
        if name is not None:
            first = self.actor_names.setdefault(name, actor_id)
            if first != actor_id:
                self.add(
                    "duplicate-actor-name",
                    "several actors share the same canonical_name",
                    resource=info.name,
                    field="canonical_name",
                    row_id=actor_id,
                    row_number=rn,
                )

    def _claim_map_row(self, info: _ResourceInfo, rn: int, row: dict[str, str | None]) -> None:
        if row.get("claim_id") is not None:
            self.mapped_claims.add(row["claim_id"])
        # Above 0, checked here: frictionless-py doesn't take exclusiveMinimum in every version section 9.4 allows.
        radius = self._ok(info, rn, row, "radius")
        if radius is not None and float(radius) <= 0:
            self.add("cell-invalid", f"radius must be above 0, not {radius}", resource=info.name, field="radius",
                     kind="radius", row_id=row.get(info.key), row_number=rn)

    def _claim_row(self, info: _ResourceInfo, rn: int, row: dict[str, str | None]) -> None:
        claim_id = row.get("id")
        if claim_id is not None:
            self.claim_rows.setdefault(claim_id, rn)
        actor_id = row.get("actor_id")
        if actor_id is not None:
            self.claimed_actors.add(actor_id)
        start, end = self._ok(info, rn, row, "start_date"), self._ok(info, rn, row, "end_date")
        if start and end and DATE_RE.match(start) and DATE_RE.match(end) and start > end:
            self.add(
                "claim-dates-invalid",
                "start_date is later than end_date",
                resource=info.name,
                field="start_date",
                row_id=claim_id,
                row_number=rn,
            )

    def _statement_row(self, info: _ResourceInfo, rn: int, row: dict[str, str | None]) -> None:
        statement_id = row.get("id")
        loc = {"resource": info.name, "row_id": statement_id, "row_number": rn}
        claim_id = row.get("claim_id")
        status = self._ok(info, rn, row, "claim_status")
        if claim_id is not None:
            self.referenced_claims.add(claim_id)
            if status in ("set-aside", "claim-rejected"):
                self.add("claim-status-invalid", f"a statement with claim_status {status} has no claim_id, but this one has one",
                         field="claim_status", kind=status, **loc)
        elif (info.name, rn, "claim_id") not in self.flagged_cells:
            if status == "claimed":
                self.add("claim-status-invalid", "a statement with claim_status claimed has a claim_id, but this one has none",
                         field="claim_status", kind="claimed", **loc)
            elif status == "claim-rejected":
                self.claim_rejected += 1
                self.add("statement-claim-rejected",
                         "statements whose claim was left out of the bundle (section 2, rule 3)", field="claim_status", **loc)
            else:  # set-aside, or a status already reported
                self.set_aside += 1
                self.add("statement-set-aside",
                         "statements set aside by claim inference (section 2, rule 3)", field="claim_status", **loc)

        values = [self._ok(info, rn, row, f) for f in ("source_text_length", "char_start", "char_end")]
        offsets = _ints(values)
        if offsets is not None:
            length, start, end = offsets
            if not start < end <= length:
                self.add(
                    "offsets-out-of-range",
                    "char_start < char_end ≤ source_text_length does not hold "
                    f"(found char_start={start}, char_end={end}, source_text_length={length})",
                    field="char_end",
                    kind="offsets",
                    **loc,
                )
            doc_id = row.get("source_document_id")
            if doc_id in self.doc_lengths and self.doc_lengths[doc_id] != length:
                self.changed_docs.add(doc_id)
                self.add(
                    "source-text-changed",
                    "source_text_length differs from the current length of the document's text; "
                    "the excerpt location is approximate (section 9.1)",
                    field="source_text_length",
                    **loc,
                )

        aliases = self._ok(info, rn, row, "raw_actor_aliases")
        if aliases is not None and "raw_actor_aliases" in info.types:
            try:
                value = json.loads(aliases)
            except ValueError:
                value = None
            if not (isinstance(value, list) and value and all(isinstance(a, str) and a != "" for a in value)):
                self.add(
                    "aliases-invalid",
                    "raw_actor_aliases must be a non-empty JSON array of non-empty strings",
                    field="raw_actor_aliases",
                    **loc,
                )

    def _check_cross_references(self, usable: dict[str, _ResourceInfo]) -> None:
        read = set(self.row_counts)
        if {"inferred_claims", "inferred_statements"} <= read:
            for claim_id, rn in self.claim_rows.items():
                if claim_id not in self.referenced_claims:
                    self.add(
                        "claim-without-statements",
                        "no statement references the claim; every claim has at least one statement",
                        resource="inferred_claims",
                        row_id=claim_id,
                        row_number=rn,
                    )
        if {"inferred_actors", "inferred_claims"} <= read:
            for actor_id, rn in self.actor_rows.items():
                if actor_id not in self.claimed_actors:
                    self.add(
                        "actor-without-claims",
                        "no claim references the actor",
                        resource="inferred_actors",
                        row_id=actor_id,
                        row_number=rn,
                    )
        claim_map = usable.get("claim_map")
        if claim_map is not None and claim_map.conventional and {"inferred_claims", "claim_map"} <= read:
            unmapped = [(c, rn) for c, rn in self.claim_rows.items() if c not in self.mapped_claims]
            for claim_id, rn in unmapped:
                self.add("claim-map-incomplete", "the claim has no row in claim_map; a map covers every claim",
                         resource="inferred_claims", row_id=claim_id, row_number=rn)
        documents = usable.get("source_documents")
        if documents is not None and "published_at" not in documents.types:
            self.add("published-at-missing", "source_documents has no published_at column", resource="source_documents", field="published_at", kind="column")

    # -- result

    def report(self) -> Report:
        issues = self.issues.issues()
        standard = list(self.rules.resources) if self.rules else []
        order = [n for n in standard if n in self.row_counts] + [n for n in self.row_counts if n not in standard]
        stats: dict[str, Any] = {
            "rows": {n: self.row_counts[n] for n in order},
            "set_aside_statements": self.set_aside,
            "claim_rejected_statements": self.claim_rejected,
            "documents_with_changed_text": len(self.changed_docs),
            "report_links": [{"report": link.report, "resource": link.resource, "template": link.template,
                              "rows": link.rows, "linked": link.linked}
                             for links in self.links.values() for link in links],
        }
        if self.error_limit_reached:
            stats["frictionless_error_limit_reached"] = True
        return Report(
            path=self.display_path,
            spec_version=self.spec_version,
            errors=[i for i in issues if i.severity == "error"],
            warnings=[i for i in issues if i.severity == "warning"],
            stats=stats,
        )


def _covers(x: str, y: str) -> bool:
    """Whether item x covers item y (section 4.5): equal, y a field of resource x, or y in folder x."""
    if x == y:
        return True
    if x.startswith(f"{REPORTS_FOLDER}/") or y.startswith(f"{REPORTS_FOLDER}/"):
        return x.endswith("/") and y.startswith(x)
    return "." not in x and y.startswith(x + ".")


def _metadata_errors(cls: Any, descriptor: dict[str, Any], exception: type) -> list[Any]:
    try:
        return list(cls.metadata_validate(copy.deepcopy(descriptor)))
    except exception as ex:  # frictionless raises on some definitions, e.g. an unknown field type
        return list(getattr(ex, "reasons", None) or [ex.error])


def _cell_message(error_type: str, note: str) -> str:
    if error_type == "constraint-error" and '"required"' in note:
        return "the cell is empty (null) in a non-null field"
    if error_type == "constraint-error":
        return f"the value breaks a constraint: {note}"
    if error_type == "unique-error":
        return f"the value is not unique: {note}"
    return f"the value does not parse as the declared type ({note})"


def _ints(values: list[str | None]) -> tuple[int, ...] | None:
    try:
        return tuple(int(v) for v in values)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _parses(value: str, fmt: str) -> bool:
    try:
        datetime.strptime(value, fmt)
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------- API


def validate(path: str | Path, *, strict: bool = False, allow: Iterable[str] = ()) -> Report:
    """Validate a snapshot bundle.

    ``path`` is a zip, a bundle folder, or a ``datapackage.json``. With
    ``strict=True``, warnings become errors, except those whose code is in
    ``allow``. Raises :class:`UnreadableBundleError` when the path cannot be read.
    """
    with _open_bundle(path) as bundle:
        validation = _Validation(bundle, str(path))
        validation.run()
        report = validation.report()
    return report.strict(allow) if strict else report
