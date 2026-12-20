"""Purpose (section 4.7): which fields to offer an analyst by default.

``purpose(descriptor)`` gives the purpose of every field and every corpus
attribute, by the precedence rules of section 4.7: ``analysis``, an element to
analyse, or ``method``, there to retrace how the bundle was made. It is advisory:
it gates nothing, and sharing labels (section 4.6) stay the only boundary.
"""

from __future__ import annotations

from typing import Any

from .rules import DEFAULT_PURPOSE, LATEST_SPEC_VERSION, PURPOSES, RULES


def _latest():
    major, minor, _ = (int(x) for x in LATEST_SPEC_VERSION.split("."))
    return RULES[(major, minor)]


def _standard_purposes() -> dict[str, dict[str, str]]:
    """The purpose of each field the latest version defines (section 5), conventional resources included."""
    rules = _latest()
    return {name: {f.name: f.purpose for f in spec.fields if f.purpose}
            for name, spec in {**rules.resources, **rules.conventional_resources}.items()}


def purpose(descriptor: dict[str, Any]) -> dict[str, dict[str, str]]:
    """The purpose of every field (as resource.field) and every corpus attribute.

    A field section 5 defines: its purpose there. Another field: its own ``purpose``, else its resource's (an extra
    or conventional resource), else ``analysis``. A corpus attribute: its ``purpose``, else ``analysis``. A value other than the two counts as absent.
    """
    standard = _standard_purposes()
    required = set(_latest().resources)       # these carry no purpose as a whole
    fields: dict[str, str] = {}
    for resource in descriptor.get("resources") or []:
        if not isinstance(resource, dict):
            continue
        name = resource.get("name")
        schema = resource.get("schema") if isinstance(resource.get("schema"), dict) else {}
        inherited = resource.get("purpose") if name not in required and resource.get("purpose") in PURPOSES else None
        for field in schema.get("fields") or []:
            if not (isinstance(field, dict) and isinstance(field.get("name"), str)):
                continue
            own = field.get("purpose") if field.get("purpose") in PURPOSES else None
            fields[f"{name}.{field['name']}"] = (standard.get(name, {}).get(field["name"]) or own or inherited
                                                 or DEFAULT_PURPOSE)
    snapshot = descriptor.get("snapshot") if isinstance(descriptor.get("snapshot"), dict) else {}
    attributes = {
        a["name"]: a["purpose"] if a.get("purpose") in PURPOSES else DEFAULT_PURPOSE
        for a in snapshot.get("corpus_attributes") or []
        if isinstance(a, dict) and isinstance(a.get("name"), str)
    }
    return {"fields": fields, "corpus_attributes": attributes}
