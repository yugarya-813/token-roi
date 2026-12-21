"""Features known BEFORE running a question. No difficulty, traps, expected_level or gold answer:
a new question would not have them, so this module only ever sees the question text (plus, per setup,
the exact prompt token count and, optionally, a cheap draft SQL with its free BigQuery dry run).
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

import yaml

from common.config import resolve
from data.generate import STATES

STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
    "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
}
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")

# word -> table it points to (a question can point to several tables)
TABLE_WORDS = {
    "claims": ("claim", "claims", "payout", "paid", "adjuster", "adjusters", "loss", "cause", "denied", "collision",
               "glass", "theft", "hail", "liability", "water", "wind", "fire", "death", "reported", "filed", "open",
               "outstanding", "reopened"),
    "policies": ("policy", "policies", "premium", "active", "cancelled", "lapsed", "expired", "insure", "insured",
                 "covering", "cover"),
    "payments": ("payment", "payments", "indemnity", "expense", "expenses", "reversed", "installment",
                 "installments"),
    "members": ("member", "members", "segment", "senior", "preferred", "standard", "living", "live", "lives",
                "resident", "residents", "born", "joined", "people"),
    "service_calls": ("call", "calls", "contact", "contacts", "contacted", "service", "complaint", "chat", "email",
                      "phone", "satisfaction", "rating", "csat", "resolved", "unresolved", "conversations"),
}
KEYWORDS = {
    "kw_payout": r"\bpay(out|outs)?\b|\bpaid\b",
    "kw_member": r"\bmembers?\b|\bresidents?\b|\bpeople\b",
    "kw_open": r"\bopen\b|\boutstanding\b|\breopened\b|\bstill\b|\bcurrently\b|\bright now\b",
    "kw_top": r"\btop\b|\bmost\b|\bhighest\b|\blargest\b|\bthree\b|\brank",
    "kw_avg": r"\baverage\b|\bmean\b|\btypical\b|\bon average\b",
    "kw_count": r"\bhow many\b|\bnumber of\b|\bcount\b",
    "kw_sum": r"\btotal\b|\bsum\b|\bcombined\b|\bhow much\b|\bspend\b|\bspent\b",
    "kw_list": r"\bwhich\b|\blist\b",
    "kw_rate": r"\brate\b|\bshare\b|\bpercent|\bratio\b",
    "kw_per": r"\bper\b|\beach\b",
    "kw_relation": r"\bboth\b|\bnever\b|\bwithin\b|\bbefore\b|\bafter\b|\bsame\b|\bat least\b|\bmore than one\b",
    "kw_money_flow": r"\bindemnity\b|\bexpenses?\b|\breversed\b|\bpayments?\b|\bnet\b|\bactually\b",
    "kw_status": r"\bactive\b|\bcancelled\b|\blapsed\b|\bexpired\b|\bdenied\b",
    "kw_location": r"\blocated\b|\bproperty\b|\bproperties\b|\brisks?\b|\bvehicles?\b|\boutside\b",
}
STOP = set("""a an the of in on at to for by from and or with without is are was were be been being do does did
what which who whom how many much is it its this that these those there their our we us you your they them
than then as per each any all some most more less least one two three four five first last next year years month
months day days during since until into over under above below between have has had made make get got ever also
only just about after before now still right currently time times""".split())


@lru_cache(maxsize=1)
def schema_vocab() -> frozenset[str]:
    """Every word in warehouse/schema_docs.yaml table/column names, descriptions and samples."""
    docs = yaml.safe_load(resolve("warehouse/schema_docs.yaml").read_text(encoding="utf-8"))
    words: set[str] = set()

    def add(text) -> None:
        words.update(w for w in re.findall(r"[a-z]+", str(text).lower().replace("_", " ")))

    for t, spec in docs["tables"].items():
        add(t)
        add(spec.get("description", ""))
        for c, col in spec["columns"].items():
            add(c)
            add(col.get("description", ""))
            for s in col.get("samples", []) or []:
                add(s)
    for d in docs.get("definitions", {}).values():
        add(d.get("rule", ""))
    for words_ in TABLE_WORDS.values():
        add(" ".join(words_))
    return frozenset(words)


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def question_features(q: str) -> dict[str, float]:
    text = q.strip()
    low = text.lower()
    words = re.findall(r"[a-z0-9$,]+", low)
    alpha = re.findall(r"[a-z]+", low)
    years = re.findall(r"\b(19|20)\d{2}\b", low)
    states_code = {w for w in re.findall(r"\b[A-Z]{2}\b", text) if w in STATES}
    states_name = {s for s in STATE_NAMES if re.search(rf"\b{s}\b", low)}
    vocab = schema_vocab()
    vocab_stems = {_stem(v) for v in vocab}
    content = [w for w in alpha if w not in STOP and len(w) > 2]
    unknown = [w for w in content if w not in vocab and _stem(w) not in vocab_stems and w not in STATE_NAMES
               and w not in MONTHS]
    tables = {t for t, ws in TABLE_WORDS.items() if any(re.search(rf"\b{w}\b", low) for w in ws)}
    f = {
        "n_chars": float(len(text)),
        "n_words": float(len(words)),
        "n_years": float(len(years)),
        "has_quarter": float(bool(re.search(r"\bq[1-4]\b|\bquarter", low))),
        "has_month": float(any(re.search(rf"\b{m}\b", low) for m in MONTHS)),
        "has_date_window": float(bool(re.search(r"\b\d+\s+(days?|months?)\b|\bwithin\b|\bbetween\b", low))),
        "has_state": float(bool(states_code or states_name)),
        "has_threshold": float(bool(re.search(r"\$\s?\d|\bmore than \d|\blonger than|\babove\b|\bover \d", low))),
        "n_unknown_words": float(len(unknown)),
        "n_tables": float(len(tables)),
    }
    for k, pat in KEYWORDS.items():
        f[k] = float(bool(re.search(pat, low)))
    return f


QUESTION_FEATURES = tuple(question_features("How many claims?").keys())


def draft_features(draft: dict | None) -> dict[str, float]:
    """draft = {"declined": bool, "sql": str | None, "bytes": int | None, "dry_error": str | None} from a cheap
    draft SQL (L1 prompt, reasoning off) and its free BigQuery dry run. None -> all zeros plus a 'missing' flag."""
    if draft is None:
        return {"draft_missing": 1.0, "draft_declined": 0.0, "draft_dry_error": 0.0, "draft_log_mb": 0.0,
                "draft_joins": 0.0}
    sql = (draft.get("sql") or "").lower()
    b = draft.get("bytes")
    return {
        "draft_missing": 0.0,
        "draft_declined": float(bool(draft.get("declined"))),
        "draft_dry_error": float(bool(draft.get("dry_error")) or (not draft.get("declined") and b is None)),
        "draft_log_mb": math.log10(1 + (b or 0) / 1e6),
        "draft_joins": float(len(re.findall(r"\bjoin\b", sql))),
    }


DRAFT_FEATURES = tuple(draft_features(None).keys())
