"""Reference validator for the Observatory Corpus Snapshot Specification.

    >>> from obs_corpus_snapshot import validate
    >>> report = validate("swiss-dailies_20261029T101100Z.zip")
    >>> report.valid, [issue.code for issue in report.errors]

See snapshot-specification-2.1.md for the format and the meaning of each issue code.
"""

from .report import Issue, Report
from .rules import CODES, ERROR_CODES, LATEST_SPEC_VERSION, WARNING_CODES
from .purpose import purpose
from .sharing import sharing
from .validator import UnreadableBundleError, validate

__version__ = "2.1.0.dev0"

__all__ = [
    "CODES",
    "ERROR_CODES",
    "Issue",
    "LATEST_SPEC_VERSION",
    "Report",
    "UnreadableBundleError",
    "WARNING_CODES",
    "__version__",
    "purpose",
    "sharing",
    "validate",
]
