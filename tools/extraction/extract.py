"""AI-assisted extraction CLI. Owner: Track 5.

Proposes values from a preserved source document; never writes VERIFIED records.

Every proposal is a DRAFT: verification "unverified", publication_status "draft".
Nothing is accepted without the two-person review.

Usage:
  python tools/extraction/extract.py data/sources/<file>.pdf --out <folder>
  python tools/extraction/extract.py <file>.pdf --out <folder> --mode rules   # no API key

AI mode (Gemini) needs GEMINI_API_KEY in the environment (never in the repo).
The document is matched to benchmark queries by its SHA-256. gold.json is never read.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_QUERIES = HERE / "benchmark" / "queries.json"
DEFAULT_MODEL = "gemini-3.5-flash"

# Lifecycle stages. CHECK these tags against data/records/README.md before relying on them.
BOUNDARIES = [
    "materials",
    "components_battery",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
]
BOUNDARY_HINTS = [
    (
        "end_of_life",
        (
            "scrap",
            "recover",
            "recycl",
            "collection",
            "end-of-life",
            "end of life",
            "dismantl",
            "waste",
        ),
    ),
    ("use", ("electricity", "grid", "fuel", "efficiency", "emission factor")),
    ("components_battery", ("battery", "cell")),
    ("materials", ("steel", "aluminium", "plastic")),
]
MAX_CHARS = 300_000  # above this, send only the pages most relevant to the questions
STOP = {
    "what",
    "which",
    "that",
    "this",
    "from",
    "must",
    "into",
    "with",
    "each",
    "per",
    "cent",
    "the",
    "for",
    "and",
    "onwards",
    "minimum",
    "share",
    "producers",
}

SYSTEM = f"""You extract values from a legal or technical document for a lifecycle-assessment database.
Rules:
- Use only the document text provided. Never use outside knowledge.
- Answer from the text as printed in this document, even if you know of later amendments.
- Give the number exactly as printed (do not convert percent to a fraction), the unit as printed,
  and an exact quote (at most 200 characters, copied character for character) that contains the number.
- pdf_page is the number in the [[PDF PAGE n]] marker above the text. It is NOT a page number printed on the page.
- boundary must be one of: {", ".join(BOUNDARIES)}.
- If the document does not answer a question, return value null and say why in note. Never guess.
- If the document itself marks the provision as omitted, deleted or substituted, say so in note.
Return ONLY a JSON object, with no other text:
{{"answers": [{{"query_id": str, "value": number or null, "unit": str or null, "boundary": str or null,
  "pdf_page": int or null, "quote": str or null, "locator": str, "note": str}}]}}"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def norm(s: str) -> str:
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    s = (
        s.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    return re.sub(r"\s+", " ", s).strip().lower()


def read_pages(path: Path) -> list:
    import pymupdf  # pip install pymupdf

    with pymupdf.open(path) as doc:
        return [page.get_text("text") for page in doc]


def keywords(question: str) -> set:
    words = re.findall(r"[a-z0-9\-/]+", question.lower())
    return {w for w in words if len(w) > 3 and w not in STOP}


def rank_pages(pages: list, question: str) -> list:
    kw = keywords(question)
    scored = [(sum(1 for w in kw if w in norm(t)), i) for i, t in enumerate(pages)]
    return sorted(scored, key=lambda x: (-x[0], x[1]))


def select_pages(pages: list, queries: list) -> list:
    if sum(len(t) for t in pages) <= MAX_CHARS:
        return list(range(len(pages)))
    keep = set()
    for q in queries:
        for _, i in rank_pages(pages, q["question"])[:6]:
            keep.update({max(0, i - 1), i, min(len(pages) - 1, i + 1)})
    return sorted(keep)


def build_context(pages: list, idxs: list) -> str:
    parts = []
    for i in idxs:
        text = (
            pages[i].strip()
            or "[no text layer on this page: scanned, not readable here]"
        )
        parts.append(f"[[PDF PAGE {i + 1}]]\n{text}")
    return "\n\n".join(parts)


def parse_json(text: str) -> dict:
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON object in model reply")
    return json.loads(text[a : b + 1])


def ask_model(client, model: str, context: str, queries: list) -> list:
    from google.genai import types

    qs = json.dumps(
        [{"query_id": q["query_id"], "question": q["question"]} for q in queries],
        indent=1,
    )
    user = f"DOCUMENT\n{context}\n\nQUESTIONS\n{qs}"
    cfg = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        temperature=0,
        response_mime_type="application/json",
        max_output_tokens=16000,
    )
    last = None
    for attempt in range(4):
        try:
            resp = client.models.generate_content(
                model=model, contents=user, config=cfg
            )
            return parse_json(resp.text or "").get("answers", [])
        except ValueError as e:  # includes JSONDecodeError
            last = e
        except (
            Exception
        ) as e:  # rate limit (429) or temporary server error: wait and retry
            last = e
            msg = str(e)
            if not any(
                c in msg
                for c in ("429", "503", "500", "RESOURCE_EXHAUSTED", "UNAVAILABLE")
            ):
                raise
            time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"model call failed after retries: {last}")


_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


def number_words_in(text: str) -> set:
    """Numbers written as English words (e.g. 'one hundred and eighty' -> 180), up to 999."""
    found, cur, seen = set(), 0, False
    for w in re.findall(r"[a-z]+", text.lower()) + ["."]:
        if w in _WORDS:
            cur, seen = cur + _WORDS[w], True
        elif w == "hundred" and seen:
            cur = (cur or 1) * 100
        elif w == "and" and seen:
            continue
        else:
            if seen:
                found.add(cur)
            cur, seen = 0, False
    return found


def check_answer(ans: dict, pages: list) -> dict:
    """Verify the quote against the document and fix the page if the quote is elsewhere."""
    res = {"quote_on_page": False, "value_in_quote": False, "page_corrected": False}
    quote, page = ans.get("quote"), ans.get("pdf_page")
    if quote:
        nq = norm(quote)
        found = [i + 1 for i, t in enumerate(pages) if nq in norm(t)]
        if isinstance(page, int) and page in found:
            res["quote_on_page"] = True
        elif found:
            ans["pdf_page"], res["quote_on_page"], res["page_corrected"] = (
                found[0],
                True,
                True,
            )
        v = ans.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            res["value_in_quote"] = (
                re.search(rf"(?<![\d.]){re.escape(f'{v:g}')}(?!\d)", quote) is not None
            )
            if not res["value_in_quote"]:
                res["value_in_quote"] = float(v) in {
                    float(n) for n in number_words_in(quote)
                }
    return res


def confidence(checks: dict) -> str:
    """A simple, explainable label built from the document checks. It is not a probability."""
    if (
        checks["quote_on_page"]
        and checks["value_in_quote"]
        and not checks["page_corrected"]
    ):
        return "high"
    if checks["quote_on_page"]:
        return "medium"
    return "low"


def _canon(value, unit):
    u = (unit or "").strip().lower()
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and (u.startswith("%") or u in ("per cent", "percent", "percentage"))
    ):
        return value / 100.0, "fraction"
    return value, u


def load_record_index(records_dir: Path) -> list:
    """Read the curated records as plain text (no database, no YAML library). Heuristic and read-only."""
    out = []
    if not records_dir.is_dir():
        return out
    for f in sorted(records_dir.rglob("*.y*ml")):
        if f.name.startswith("_") or "proposed" in f.parts:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        ck = re.search(r"^\s*citation_key:\s*['\"]?([\w.\-]+)", text, re.MULTILINE)
        val = re.search(r"^value:\s*([-+0-9.eE]+)\s*$", text, re.MULTILINE)
        unit = re.search(r"^unit:\s*['\"]?([^'\"\n#]+)", text, re.MULTILINE)
        code = re.search(r"^code:\s*['\"]?([\w.\-]+)", text, re.MULTILINE)
        loc = re.search(r"^\s*locator:\s*(.+)$", text, re.MULTILINE)
        if ck and val:
            out.append(
                {
                    "file": f.name,
                    "code": code.group(1) if code else f.stem,
                    "citation_key": ck.group(1),
                    "value": float(val.group(1)),
                    "unit": (unit.group(1).strip() if unit else ""),
                    "locator": loc.group(1) if loc else "",
                }
            )
    return out


def compare_with_records(
    query_id: str, citation_key: str, value, unit, index: list
) -> list:
    """Flag duplicates and conflicts against existing records. Conservative: a record counts as the same
    quantity only if every word of the query id appears in the record code (ignoring a leading 'eol')."""
    findings = []
    pv, pu = _canon(value, unit)
    if not isinstance(pv, (int, float)):
        return findings
    qwords = set(query_id.lower().split("-"))
    for rec in index:
        if rec["citation_key"] != citation_key:
            continue
        rv, ru = _canon(rec["value"], rec["unit"])
        cwords = set(rec["code"].lower().replace("_", "-").split("-")) - {"eol"}
        same_quantity = qwords <= cwords or (cwords <= qwords and len(cwords) > 2)
        same_value = ru == pu and abs(rv - pv) < 1e-9
        if same_value:
            findings.append(
                {"kind": "duplicate", "record": rec["code"], "file": rec["file"]}
            )
        elif same_quantity:
            findings.append(
                {
                    "kind": "conflict",
                    "record": rec["code"],
                    "file": rec["file"],
                    "record_value": f"{rec['value']} {rec['unit']}".strip(),
                    "proposed_value": f"{value} {unit or ''}".strip(),
                }
            )
    return findings


def guess_boundary(question: str):
    q = question.lower()
    for tag, hints in BOUNDARY_HINTS:
        if any(h in q for h in hints):
            return tag
    return None


def rules_answers(pages: list, queries: list) -> list:
    """Crude no-key baseline: best-matching pages, then the number after the year in the question."""
    out = []
    for q in queries:
        question = q["question"]
        years = [
            re.sub(r"\s*-\s*", "-", y)
            for y in re.findall(r"\d{4}\s*-\s*\d{2}", question)
        ]
        pct = bool(re.search(r"per ?cent|percentage|%", question, re.IGNORECASE))
        ans = {
            "query_id": q["query_id"],
            "value": None,
            "unit": "%" if pct else None,
            "boundary": guess_boundary(question),
            "pdf_page": None,
            "quote": None,
            "locator": "",
            "note": "rules baseline",
        }
        for _, i in rank_pages(pages, question)[:3]:
            text = norm(pages[i])
            for y in years:
                m = re.search(re.escape(y) + r"\D{0,40}?(\d+(?:\.\d+)?)", text)
                if m:
                    num = float(m.group(1))
                    ans.update(
                        value=int(num) if num.is_integer() else num,
                        pdf_page=i + 1,
                        quote=text[m.start() : m.end()],
                    )
                    break
            if ans["value"] is not None:
                break
        out.append(ans)
    return out


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("document", type=Path)
    p.add_argument("--out", type=Path, default=Path("data/records/proposed"))
    p.add_argument("--queries", type=Path, default=DEFAULT_QUERIES)
    p.add_argument("--mode", choices=["ai", "rules"], default="ai")
    p.add_argument(
        "--records",
        type=Path,
        default=HERE.parents[1] / "data" / "records",
        help="curated records, read only, for the duplicate and conflict check",
    )
    p.add_argument(
        "--model", default=os.environ.get("MOBIUS_EXTRACT_MODEL", DEFAULT_MODEL)
    )
    args = p.parse_args()

    if not args.document.is_file():
        print(f"not a file: {args.document}", file=sys.stderr)
        return 2
    if not args.queries.is_file():
        print(f"queries file not found: {args.queries}", file=sys.stderr)
        return 2
    digest = sha256(args.document)
    items = json.loads(args.queries.read_text(encoding="utf-8")).get("items", [])
    mine = [q for q in items if q.get("document_sha256") == digest]
    if not mine:
        print(
            f"no benchmark queries for this document (sha256 {digest}).",
            file=sys.stderr,
        )
        print(
            "known documents: "
            + ", ".join(sorted({q["document_sha256"][:12] for q in items})),
            file=sys.stderr,
        )
        return 3

    pages = read_pages(args.document)
    scanned = [i + 1 for i, t in enumerate(pages) if len(t.strip()) < 20]
    prompt_sha = hashlib.sha256(SYSTEM.encode()).hexdigest()
    extraction = {
        "method": args.mode,
        "model": None,
        "prompt_sha256": None,
        "status": "ok",
        "pages_total": len(pages),
        "scanned_pages": scanned,
        "document_sent_to_model": {"name": args.document.name, "sha256": digest}
        if args.mode == "ai"
        else None,
        "run_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    }

    if args.mode == "ai":
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            print(
                "GEMINI_API_KEY is not set. Set it in this terminal only; never commit it.",
                file=sys.stderr,
            )
            return 2
        try:
            from google import genai  # pip install google-genai
        except ImportError:
            print("missing package: pip install google-genai", file=sys.stderr)
            return 2
        idxs = select_pages(pages, mine)
        extraction.update(
            method="ai",
            provider="google-gemini",
            model=args.model,
            prompt_sha256=prompt_sha,
            pages_sent=len(idxs),
        )
        answers = ask_model(
            genai.Client(api_key=key), args.model, build_context(pages, idxs), mine
        )
    else:
        extraction["method"] = "rules"
        answers = rules_answers(pages, mine)

    by_id = {a.get("query_id"): a for a in answers if isinstance(a, dict)}
    cite = {q["query_id"]: q["citation_key"] for q in mine}
    record_index = load_record_index(args.records)
    extraction["records_compared"] = len(record_index)
    values, unanswered = [], []
    for q in mine:
        a = by_id.get(q["query_id"])
        if not a or a.get("value") is None:
            unanswered.append(
                {
                    "query_id": q["query_id"],
                    "note": (a or {}).get("note", "no answer returned"),
                }
            )
            continue
        if a.get("boundary") not in BOUNDARIES:
            a["boundary"] = None
        checks = check_answer(a, pages)
        findings = compare_with_records(
            q["query_id"], q["citation_key"], a["value"], a.get("unit"), record_index
        )
        values.append(
            {
                "query_id": q["query_id"],
                "citation_key": cite[q["query_id"]],
                "value": a["value"],
                "unit": a.get("unit"),
                "boundary": a.get("boundary"),
                "pdf_page": a.get("pdf_page"),
                "quote": a.get("quote"),
                "locator": a.get("locator", ""),
                "note": a.get("note", ""),
                "checks": checks,
                "confidence": confidence(checks),
                "record_check": findings,
            }
        )

    proposal = {
        "source_document_sha256": digest,
        "verification": "unverified",
        "publication_status": "draft",
        "extraction": extraction,
        "values": values,
        "unanswered": unanswered,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{args.document.stem}.proposal.json"
    out.write_text(
        json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    flagged = sum(
        1
        for v in values
        if not (v["checks"]["quote_on_page"] and v["checks"]["value_in_quote"])
    )
    dup = sum(1 for v in values for f in v["record_check"] if f["kind"] == "duplicate")
    conf = sum(1 for v in values for f in v["record_check"] if f["kind"] == "conflict")
    print(
        f"wrote {out}: {len(values)} proposed, {len(unanswered)} unanswered, {flagged} flagged for the reviewer; "
        f"vs {len(record_index)} records: {dup} duplicate, {conf} conflict"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
