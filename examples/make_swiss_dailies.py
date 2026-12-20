"""Write the example snapshot in examples/swiss-dailies/.

A small, fictional corpus that carries every standard field. It doubles as a
minimal producer: it follows the writing advice of section 9.3 of the
specification (csv.writer with "\\n", JSON arrays, UTC timestamps, lowercase
booleans, offsets in code points). Its descriptor is the specification's
Appendix A; the test suite checks that the two stay identical.

    python examples/make_swiss_dailies.py
    snapshot-validate examples/swiss-dailies --strict
"""

from __future__ import annotations

import csv
import json
import unicodedata
from html import escape
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "swiss-dailies"

INFERRED_AT = datetime(2026, 10, 29, 9, 30, tzinfo=timezone.utc)
CLAIMED_AT = datetime(2026, 10, 29, 9, 45, tzinfo=timezone.utc)

DOCUMENTS = [
    {
        "id": "doc-001",
        "text": (
            "Lausanne, 26 octobre. La conseillère municipale Claire Dubois a déclaré lundi que "
            "les tarifs des transports publics doivent baisser dès janvier. Selon elle, la hausse "
            "prévue pénaliserait surtout les familles. L'Association des usagers du rail alpin "
            "soutient une baisse des tarifs."
        ),
        "origin_system": "example-api",
        "origin_id": "a-1001",
        "type": "article",
        "updated_at": datetime(2026, 10, 27, 6, 0, tzinfo=timezone.utc),
        "published_at": date(2026, 10, 26),
        "title": "Claire Dubois veut des transports publics moins chers",
        "url": "https://example.org/quotidien-lemanique/2026/10/26/tarifs",
        "outlet": "Le Quotidien Lémanique",
        "author": "Marie Rochat", "author_source": "metadata", "license": "CC BY 4.0",
        "language": "fr",
        "main_point": "A city councillor calls for lower public transport fares from January.",
        "translation_status": None, "original_text": None, "original_title": None, "original_language": None,
        "inference_status": "ok",
        "paywalled": False,
    },
    {
        "id": "doc-002",
        "text": (
            "Zürich, 28. Oktober. Claire Dubois bekräftigte am Mittwoch, die Tarife des öffentlichen "
            "Verkehrs müssten ab Januar sinken. Die regionalen Verkehrsbetriebe halten dagegen, eine "
            "Senkung sei ohne zusätzliche Mittel nicht finanzierbar."
        ),
        "origin_system": "example-api",
        "origin_id": "a-1002",
        "type": "article",
        "updated_at": datetime(2026, 10, 28, 18, 30, tzinfo=timezone.utc),
        "published_at": date(2026, 10, 28),
        "title": "Streit um die Tarife im öffentlichen Verkehr",
        "url": "https://example.org/zuercher-abendpost/2026/10/28/tarife",
        "outlet": "Zürcher Abendpost",
        "author": None, "author_source": None, "license": None,
        "language": "de",
        "main_point": "Transport operators reject a fare cut without extra funding.",
        "translation_status": None, "original_text": None, "original_title": None, "original_language": None,
        "inference_status": "ok",
        "paywalled": True,
    },
]

ACTORS = [
    {"id": "actor-1", "canonical_name": "Claire Dubois", "kind": "person"},
    {"id": "actor-2", "canonical_name": "Association des usagers du rail alpin", "kind": "organisation"},
    {"id": "actor-3", "canonical_name": "Regional transport operators", "kind": "organisation"},
]

# Each statement names the exact excerpt it was inferred from; offsets are computed from it.
STATEMENTS = [
    ("st-1", "doc-001", "claim-1", "Public transport fares must fall from January.",
     "les tarifs des transports publics doivent baisser dès janvier", ["Claire Dubois"]),
    ("st-2", "doc-001", "claim-2", "The planned fare increase would mainly penalise families.",
     "la hausse prévue pénaliserait surtout les familles", ["elle"]),
    ("st-3", "doc-001", "claim-3", "The Alpine Rail Users' Association supports lowering fares.",
     "L'Association des usagers du rail alpin soutient une baisse des tarifs",
     ["L'Association des usagers du rail alpin"]),
    ("st-4", "doc-002", "claim-1", "Public transport fares must be lowered from January.",
     "die Tarife des öffentlichen Verkehrs müssten ab Januar sinken", ["Claire Dubois"]),
    ("st-5", "doc-002", "claim-4", "A fare reduction cannot be financed without additional funds.",
     "eine Senkung sei ohne zusätzliche Mittel nicht finanzierbar", ["Die regionalen Verkehrsbetriebe"]),
]

# How each statement connects to the topic anchor (corpus attribute topic_anchor), and each connected claim's context.
ARTICULATION = {"st-1": "explicit", "st-2": "text", "st-3": "explicit", "st-4": "explicit", "st-5": "explicit"}
CONTEXTS = {"claim-2": "A fare increase is what lower fares would avoid, so who it penalises bears on what riders pay."}

CLAIMS = [
    ("claim-1", "actor-1", "Public transport fares should be lowered from January.", "Lower fares from January"),
    ("claim-2", "actor-1", "The planned fare increase would mainly penalise families.", "The increase hits families"),
    ("claim-3", "actor-2", "Public transport fares should be lowered.", None),
    ("claim-4", "actor-3", "Lowering fares is not affordable without additional funding.", "No cut without funding"),
]


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cell(value: object) -> object:
    """Serialise one value as section 3.3 requires; None stays None (an empty cell)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return timestamp(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    return value


def write_table(name: str, header: list[str], rows: list[list[object]]) -> None:
    with open(OUT / "data" / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([[cell(v) for v in row] for row in rows])


def main() -> None:
    descriptor = json.loads((HERE / "swiss-dailies" / "datapackage.json").read_text(encoding="utf-8"))
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "reports" / "statements").mkdir(parents=True, exist_ok=True)

    def header(resource: str) -> list[str]:
        r = next(r for r in descriptor["resources"] if r["name"] == resource)
        return [f["name"] for f in r["schema"]["fields"]]

    texts = {}
    for d in DOCUMENTS:
        d["text"] = unicodedata.normalize("NFC", d["text"])
        texts[d["id"]] = d["text"]
    write_table("source_documents", header("source_documents"), [[d[k] for k in header("source_documents")] for d in DOCUMENTS])
    write_table("inferred_actors", header("inferred_actors"), [[a[k] for k in header("inferred_actors")] for a in ACTORS])

    statement_rows = []
    claim_days: dict[str, list[date]] = {}
    published = {d["id"]: d["published_at"] for d in DOCUMENTS}
    for sid, doc, claim, text, excerpt, aliases in STATEMENTS:
        start = texts[doc].index(excerpt)  # Python str indices are code points
        row = {
            "id": sid, "source_document_id": doc, "claim_id": claim, "claim_status": "claimed" if claim else "set-aside", "text": text,
            "inferred_at": INFERRED_AT, "inference_tool": "karaage", "inference_version": "1.2.0",
            "source_text_length": len(texts[doc]), "char_start": start, "char_end": start + len(excerpt),
            "raw_actor_aliases": aliases, "articulation": ARTICULATION[sid], "inference_profile": "default",
        }
        statement_rows.append([row[k] for k in header("inferred_statements")])
        claim_days.setdefault(claim, []).append(published[doc])
    write_table("inferred_statements", header("inferred_statements"), statement_rows)

    claim_rows = []
    for cid, actor, text, short in CLAIMS:
        row = {
            "id": cid, "actor_id": actor, "text": text, "text_short": short, "inferred_at": CLAIMED_AT,
            "inference_tool": "example-claimer", "inference_version": "0.3.1",
            "start_date": min(claim_days[cid]), "end_date": max(claim_days[cid]),
            "articulation": "connected" if cid in CONTEXTS else "explicit", "context": CONTEXTS.get(cid),
        }
        claim_rows.append([row[k] for k in header("inferred_claims")])
    write_table("inferred_claims", header("inferred_claims"), claim_rows)

    # Revision 2: a map of the claims: one cluster (fares should fall), and one claim as noise.
    map_rows = {"claim-1": (-1.2, 0.8, 0), "claim-2": (-0.4, -0.2, 0), "claim-3": (-1.0, 1.1, 0), "claim-4": (1.3, -0.9, -1)}
    write_table("claim_map", header("claim_map"),
                [[cid, x, y, 0.25, cluster] for cid, (x, y, cluster) in map_rows.items()])

    write_reports()


def page(title: str, body: str) -> str:
    return (f'<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8"><title>{escape(title)}</title></head>\n'
            f"<body>\n<h1>{escape(title)}</h1>\n{body}\n</body>\n</html>\n")


def write_reports() -> None:
    """reports/: the index, and a report of statement inference with a page per document (section 4.4)."""
    reports = OUT / "reports"
    (reports / "index.html").write_text(page("Reports", (
        '<p>Open the report of statement inference: <a href="statements/index.html">statements/index.html</a>.</p>')),
        encoding="utf-8")
    docs = "".join(f'<li><a href="{d["id"]}.html">{d["id"]}</a></li>' for d in DOCUMENTS)
    (reports / "statements" / "index.html").write_text(page("Statement inference", (
        "<p>Statements extracted from each document by Karaage, without errors.</p>\n"
        f"<ul>{docs}</ul>")), encoding="utf-8")
    for d in DOCUMENTS:
        items = "".join(f'<li id="{sid}">{escape(text)}</li>' for sid, doc, _, text, *_ in STATEMENTS if doc == d["id"])
        (reports / "statements" / f'{d["id"]}.html').write_text(page(d["id"], (
            f'<p><a href="index.html">Statement inference</a></p>\n<p>Fetched, cleaned and processed without errors.</p>\n'
            f"<ol>{items}</ol>")), encoding="utf-8")


if __name__ == "__main__":
    main()
