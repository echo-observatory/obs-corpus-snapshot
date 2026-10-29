"""Validation results: issues grouped by code, resource, field and kind of problem."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from dataclasses import field as _field
from typing import Any, Iterable

from .rules import CODES

#: How many affected ids and row numbers an issue lists.
MAX_LISTED = 20


@dataclass
class Issue:
    """One problem, possibly repeated on many rows.

    ``row_ids`` holds the ``id`` of the first affected rows (when the table has
    one) and ``row_numbers`` their position in the CSV file, counting the
    header as row 1. Both are truncated to the first 20; ``count`` is the total.
    """

    code: str
    severity: str
    message: str
    resource: str | None = None
    field: str | None = None
    count: int = 0
    row_ids: list[str] = _field(default_factory=list)
    row_numbers: list[int] = _field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"code": self.code, "severity": self.severity, "message": self.message, "count": self.count}
        if self.resource is not None:
            d["resource"] = self.resource
        if self.field is not None:
            d["field"] = self.field
        if self.row_ids:
            d["row_ids"] = list(self.row_ids)
        if self.row_numbers:
            d["row_numbers"] = list(self.row_numbers)
        return d

    def location(self) -> str:
        if self.resource and self.field:
            return f"{self.resource}.{self.field}"
        return self.resource or self.field or ""


@dataclass
class Report:
    """The result of validating one bundle."""

    path: str
    spec_version: str | None
    errors: list[Issue]
    warnings: list[Issue]
    stats: dict[str, Any]

    @property
    def valid(self) -> bool:
        """True when there are no errors."""
        return not self.errors

    def issues(self) -> list[Issue]:
        return [*self.errors, *self.warnings]

    def codes(self) -> set[str]:
        """The codes of all issues, errors and warnings alike."""
        return {i.code for i in self.issues()}

    def strict(self, allow: Iterable[str] = ()) -> "Report":
        """A copy where warnings become errors, except those whose code is in ``allow``."""
        allowed = set(allow)
        promoted = [
            replace(w, severity="error", message=f"{w.message} (warning treated as an error in strict mode)")
            for w in self.warnings
            if w.code not in allowed
        ]
        kept = [w for w in self.warnings if w.code in allowed]
        return replace(self, errors=[*self.errors, *promoted], warnings=kept)

    def to_dict(self) -> dict[str, Any]:
        from . import __version__

        return {
            "path": self.path,
            "valid": self.valid,
            "spec_version": self.spec_version,
            "validator_version": __version__,
            "errors": [i.to_dict() for i in self.errors],
            "warnings": [i.to_dict() for i in self.warnings],
            "stats": self.stats,
        }

    def to_json(self, **kw: Any) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, **kw)

    def format_text(self) -> str:
        """A human-readable summary."""
        status = "valid" if self.valid else "INVALID"
        lines = [
            f"{self.path}: {status} ({_plural(len(self.errors), 'error')}, {_plural(len(self.warnings), 'warning')})"
        ]
        for issue in self.issues():
            loc = issue.location()
            head = f"{issue.severity:<7} {issue.code}"
            if loc:
                head += f"  {loc}"
            if issue.count > 1:
                head += f"  ({_plural(issue.count, 'occurrence')})"
            lines.append(head)
            lines.append(f"        {issue.message}")
            if issue.row_ids:
                more = "…" if issue.count > len(issue.row_ids) else ""
                lines.append(f"        ids: {', '.join(issue.row_ids)}{more}")
            elif issue.row_numbers:
                more = "…" if issue.count > len(issue.row_numbers) else ""
                lines.append(f"        rows: {', '.join(map(str, issue.row_numbers))}{more}")
        rows = self.stats.get("rows") or {}
        if rows:
            lines.append("rows: " + ", ".join(f"{k} {v}" for k, v in rows.items()))
        return "\n".join(lines)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


class IssueCollector:
    """Accumulates occurrences into grouped issues."""

    def __init__(self) -> None:
        self._issues: dict[tuple, Issue] = {}

    def add(
        self,
        code: str,
        message: str,
        *,
        resource: str | None = None,
        field: str | None = None,
        kind: str | None = None,
        row_id: str | None = None,
        row_number: int | None = None,
        count: int = 1,
    ) -> None:
        """Record one occurrence.

        Occurrences with the same code, resource, field and kind are grouped;
        ``kind`` defaults to the message, so pass a stable ``kind`` whenever
        the message varies from row to row. The first message is kept.
        """
        key = (code, resource, field, kind if kind is not None else message)
        issue = self._issues.get(key)
        if issue is None:
            issue = Issue(code, CODES[code].severity, message, resource, field)
            self._issues[key] = issue
        issue.count += count
        if row_id is not None and len(issue.row_ids) < MAX_LISTED:
            issue.row_ids.append(row_id)
        if row_number is not None and len(issue.row_numbers) < MAX_LISTED:
            issue.row_numbers.append(row_number)

    def has(self, code: str, resource: str | None = None) -> bool:
        return any(k[0] == code and (resource is None or k[1] == resource) for k in self._issues)

    def issues(self) -> list[Issue]:
        order = {c: i for i, c in enumerate(CODES)}
        return sorted(
            self._issues.values(),
            key=lambda i: (order[i.code], i.resource or "", i.field or ""),
        )
