"""Command line: ``snapshot-validate PATH [--json] [--strict [--allow CODE]...]``.

Exit codes: 0 when valid, 1 when there are errors, 2 when the path cannot be read.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .rules import LATEST_SPEC_VERSION, WARNING_CODES
from .validator import UnreadableBundleError, validate


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="snapshot-validate",
        description="Validate an Observatory corpus snapshot (a zip, a bundle folder or a datapackage.json).",
        epilog="Exit codes: 0 valid, 1 errors, 2 the path cannot be read.",
    )
    parser.add_argument("path", help="zip archive, bundle folder, or datapackage.json")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors (for producers' CI)")
    parser.add_argument(
        "--allow",
        metavar="CODE",
        action="append",
        default=[],
        choices=WARNING_CODES,
        help="with --strict, keep this warning a warning (repeatable)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__} (specification {LATEST_SPEC_VERSION})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = validate(args.path, strict=args.strict, allow=args.allow)
    except UnreadableBundleError as e:
        print(f"snapshot-validate: {e}", file=sys.stderr)
        return 2
    print(report.to_json(indent=2) if args.json else report.format_text())
    return 0 if report.valid else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
