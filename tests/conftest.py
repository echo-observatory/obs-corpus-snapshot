from __future__ import annotations

import csv
import io
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any, Callable

import pytest

from obs_corpus_snapshot import Report, validate

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "swiss-dailies"
SPEC = REPO / "snapshot-specification-2.0.md"


class Bundle:
    """A writable copy of the example bundle, with helpers to break it."""

    def __init__(self, root: Path) -> None:
        self.root = root

    # descriptor

    @property
    def descriptor_path(self) -> Path:
        return self.root / "datapackage.json"

    def descriptor(self) -> dict[str, Any]:
        return json.loads(self.descriptor_path.read_text(encoding="utf-8"))

    def edit(self, fn: Callable[[dict[str, Any]], Any]) -> None:
        d = self.descriptor()
        fn(d)
        self.descriptor_path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def resource(d: dict[str, Any], name: str) -> dict[str, Any]:
        return next(r for r in d["resources"] if r["name"] == name)

    @classmethod
    def field(cls, d: dict[str, Any], resource: str, name: str) -> dict[str, Any]:
        return next(f for f in cls.resource(d, resource)["schema"]["fields"] if f["name"] == name)

    def edit_field(self, resource: str, name: str, fn: Callable[[dict[str, Any]], Any]) -> None:
        self.edit(lambda d: fn(self.field(d, resource, name)))

    # tables

    def csv_path(self, resource: str) -> Path:
        return self.root / "data" / f"{resource}.csv"

    def rows(self, resource: str) -> list[list[str]]:
        with open(self.csv_path(resource), newline="", encoding="utf-8") as fh:
            return list(csv.reader(fh))

    def write_rows(self, resource: str, rows: list[list[str]]) -> None:
        with open(self.csv_path(resource), "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerows(rows)

    def set_cell(self, resource: str, row_id: str, column: str, value: str) -> None:
        rows = self.rows(resource)
        col = rows[0].index(column)
        for row in rows[1:]:
            if row[0] == row_id:
                row[col] = value
                break
        else:
            raise KeyError(row_id)
        self.write_rows(resource, rows)

    def add_column(self, resource: str, field: dict[str, Any], value: str = "") -> None:
        """Add a field and its column. The field is labelled public unless it says otherwise (section 4.6)."""
        field = {"sharing": "public", **field}
        self.edit(lambda d: self.resource(d, resource)["schema"]["fields"].append(field))
        rows = self.rows(resource)
        rows[0].append(field["name"])
        for row in rows[1:]:
            row.append(value)
        self.write_rows(resource, rows)

    def drop_column(self, resource: str, name: str) -> None:
        def fn(d: dict[str, Any]) -> None:
            schema = self.resource(d, resource)["schema"]
            schema["fields"] = [f for f in schema["fields"] if f["name"] != name]

        self.edit(fn)
        rows = self.rows(resource)
        col = rows[0].index(name)
        self.write_rows(resource, [r[:col] + r[col + 1 :] for r in rows])

    def append_row(self, resource: str, values: dict[str, str]) -> None:
        rows = self.rows(resource)
        rows.append([values.get(name, "") for name in rows[0]])
        self.write_rows(resource, rows)

    def zip(self, path: Path, prefix: str = "") -> Path:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(self.root.rglob("*")):
                if f.is_file():
                    z.write(f, prefix + f.relative_to(self.root).as_posix())
        return path

    def validate(self, **kw: Any) -> Report:
        return validate(self.root, **kw)


@pytest.fixture
def bundle(tmp_path: Path) -> Bundle:
    root = tmp_path / "swiss-dailies"
    shutil.copytree(EXAMPLE, root)
    return Bundle(root)


def codes(report: Report) -> set[str]:
    return report.codes()


def issue(report: Report, code: str):
    found = [i for i in report.issues() if i.code == code]
    assert found, f"no {code} in {sorted(codes(report))}"
    return found[0]
