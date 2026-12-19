"""Sharing labels (section 4.6): what may leave the data boundary.

``sharing(descriptor, files)`` gives the effective label of every field, every
corpus attribute and each given file, by the precedence rules of section 4.6.
Anything unlabelled, or labelled with something else than the two values,
counts as restricted.
"""

from __future__ import annotations

from typing import Any, Iterable

from .rules import RULES, LATEST_SPEC_VERSION

PUBLIC = "public"
RESTRICTED = "restricted"
LABELS = (PUBLIC, RESTRICTED)


def _standard_resources() -> frozenset[str]:
    major, minor, _ = (int(x) for x in LATEST_SPEC_VERSION.split("."))
    return frozenset(RULES[(major, minor)].resources)


def field_label(resource: dict[str, Any], field: dict[str, Any], *, standard: bool) -> str | None:
    """A field's declared label: its own, else its extra resource's; None when it has none."""
    own = field.get("sharing")
    if own in LABELS:
        return own
    if not standard and resource.get("sharing") in LABELS:
        return resource["sharing"]
    return None


def file_label(entries: Iterable[dict[str, Any]], path: str) -> str | None:
    """The label of the snapshot.files entry with the longest path matching path, or None."""
    best: tuple[int, str] | None = None
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("sharing") not in LABELS or not isinstance(entry.get("path"), str):
            continue
        p = entry["path"]
        if p == path or (p.endswith("/") and path.startswith(p)):
            if best is None or len(p) > best[0]:
                best = (len(p), entry["sharing"])
    return best[1] if best else None


def counted(path: str) -> bool:
    """Whether a bundle-relative path needs a label: not a system file (.DS_Store, __MACOSX/)."""
    return not any(part.startswith(".") or part == "__MACOSX" for part in path.split("/"))


def sharing(descriptor: dict[str, Any], files: Iterable[str] = ()) -> dict[str, dict[str, str]]:
    """The effective label of every field (as resource.field), corpus attribute and given file.

    ``files`` are bundle-relative paths with ``/`` separators. ``datapackage.json``
    is public; a data table's file takes no label (its cells take their field's).
    """
    standard = _standard_resources()
    fields: dict[str, str] = {}
    for resource in descriptor.get("resources") or []:
        if not isinstance(resource, dict):
            continue
        schema = resource.get("schema") if isinstance(resource.get("schema"), dict) else {}
        for field in schema.get("fields") or []:
            if isinstance(field, dict) and isinstance(field.get("name"), str):
                label = field_label(resource, field, standard=resource.get("name") in standard)
                fields[f"{resource.get('name')}.{field['name']}"] = label or RESTRICTED
    snapshot = descriptor.get("snapshot") if isinstance(descriptor.get("snapshot"), dict) else {}
    attributes = {
        a["name"]: a["sharing"] if a.get("sharing") in LABELS else RESTRICTED
        for a in snapshot.get("corpus_attributes") or []
        if isinstance(a, dict) and isinstance(a.get("name"), str)
    }
    entries = snapshot.get("files") if isinstance(snapshot.get("files"), list) else []
    tables = {r.get("path") for r in descriptor.get("resources") or [] if isinstance(r, dict)}
    labelled_files = {}
    for path in files:
        if path == "datapackage.json":
            labelled_files[path] = PUBLIC
        elif path not in tables:
            labelled_files[path] = file_label(entries, path) or RESTRICTED
    return {"fields": fields, "corpus_attributes": attributes, "files": labelled_files}
