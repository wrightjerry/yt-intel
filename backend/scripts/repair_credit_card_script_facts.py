"""Patch credit-card script narration to match the cleaned Claim Ledger.

Deterministic factual repairs only — no LLM invention. Removes wrong figures
(all-time high / $29B / Q1 2024 / TransUnion) and remaps claim_ids.
"""

from __future__ import annotations

import copy
import re

from app.config import get_settings
from app.db.session import get_session_factory
from app.models import ProductionClaim, ProductionProject, ProductionScriptRevision
from app.production.duration import duration_report, estimate_seconds
from app.production.script_passes.helpers import narration_word_count

PID = "419d3f26-6a28-4160-b6f4-776766652c96"

# Beat-level narration replacements keyed by beat id (rev 4)
BEAT_FIXES: dict[str, dict] = {
    "b1": {
        "narration": (
            "Picture this: Americans now owe about one point two six three trillion dollars "
            "on their credit cards. As of the second quarter of twenty twenty-six, that total "
            "sits close to—but below—the record one point two eight trillion reached in the "
            "fourth quarter of twenty twenty-five, according to the Federal Reserve Bank of "
            "New York. Every swipe, every monthly statement, adds up to a national burden near "
            "historic highs. How did we get here? And why does it feel harder than ever to "
            "escape this debt?"
        ),
        "claim_keys": ["1263t"],
    },
    "b5": {
        "narration": (
            "This crisis isn’t just about dollars and cents. With about one point two six three "
            "trillion dollars owed as of the second quarter of twenty twenty-six, according to "
            "the Federal Reserve Bank of New York—close to, but below, the prior-quarter record—"
            "the emotional toll is just as real as the financial one. For millions, debt means "
            "daily stress, delayed dreams, and tough choices that ripple through families and "
            "communities. The stakes couldn’t be higher."
        ),
        "claim_keys": ["1263t"],
    },
    "b7": {
        "narration": (
            "So, what’s driving the recent surge in credit card debt? It’s not just reckless "
            "spending. According to Federal Reserve research, strong consumer spending and "
            "rising prices are factors contributing to higher balances. Inflation is making "
            "essentials cost more. When prices climb and households keep spending, revolving "
            "balances climb with them."
        ),
        "claim_keys": ["spending"],
    },
    "b8": {
        "narration": (
            "The numbers tell the story. During the second quarter of twenty twenty-six, "
            "Americans added about twenty-one billion dollars in credit-card balances, "
            "rising from about one point two five two trillion to one point two six three "
            "trillion, according to the Federal Reserve Bank of New York. It shows how "
            "quickly balances can grow, especially when millions rely on credit to bridge "
            "the gap between paychecks and rising costs."
        ),
        "claim_keys": ["21b", "1263t"],
    },
    "b9": {
        "narration": (
            "But what does this mean for the average person? Among Americans with any type "
            "of debt in LendingTree’s first-quarter twenty twenty-six credit-report sample, "
            "average bank- and retail-card debt was seven thousand, seven hundred fifty-six "
            "dollars—up one point nine percent from seven thousand, six hundred fifteen "
            "dollars a year earlier. For many households, it’s an overwhelming number—"
            "especially when interest keeps piling on and minimum payments barely reduce "
            "the balance."
        ),
        "claim_keys": ["7756"],
    },
    "b20": {
        "narration": (
            "For millions, debt isn’t just a financial problem—it’s an emotional one. "
            "Anxiety and shame are common. Many Americans delay milestones—like marriage, "
            "homeownership, or starting a family—because of debt. The constant worry can "
            "strain relationships and erode self-esteem. The national backdrop is hard to "
            "ignore: as of the second quarter of twenty twenty-six, U.S. credit-card "
            "balances were about one point two six three trillion dollars."
        ),
        "claim_keys": ["1263t"],
    },
    "b33": {
        "narration": (
            "After everything we've seen, one thing is clear: credit card debt in America "
            "isn't just about individual choices or a lack of discipline. It's about a "
            "system—engineered, refined, and optimized—to keep people borrowing. The "
            "numbers are staggering: as of the second quarter of twenty twenty-six, "
            "Americans owe about one point two six three trillion dollars on their credit "
            "cards—close to, but below, the record one point two eight trillion reached in "
            "the fourth quarter of twenty twenty-five, according to the New York Fed. "
            "Among Americans with any debt in LendingTree’s first-quarter twenty twenty-six "
            "sample, average bank- and retail-card debt was seven thousand, seven hundred "
            "fifty-six dollars, up one point nine percent from a year earlier. And "
            "depending on the issuer’s minimum-payment formula, paying only the minimum on "
            "a high-APR balance can stretch repayment across many years and substantially "
            "increase total interest. These aren't just numbers. They're the result of "
            "industry practices, consumer behavior, and economic pressures. Even "
            "responsible, financially savvy people can get trapped—not because they're "
            "careless, but because the odds are often stacked against them."
        ),
        "claim_keys": ["1263t", "7756", "minimum"],
    },
}


def _key_map(claims: list[ProductionClaim]) -> dict[str, str]:
    """Map repair keys → claim ids from freshness_json or text heuristics."""
    out: dict[str, str] = {}
    for c in claims:
        key = (c.freshness_json or {}).get("key")
        if key:
            out[str(key)] = c.id
            continue
        t = c.claim_text
        if "7,756" in t:
            out["7756"] = c.id
        elif "$1.263" in t or "1.263 trillion" in t:
            out["1263t"] = c.id
        elif "$21 billion" in t:
            out["21b"] = c.id
        elif "Strong consumer spending" in t:
            out["spending"] = c.id
        elif "minimum-payment" in t or "minimum payment" in t.lower():
            out["minimum"] = c.id
        elif "J.P. Morgan" in t:
            out["jpm"] = c.id
        elif "Higher payments" in t:
            out["higher_pay"] = c.id
    return out


_BAD_FACT = re.compile(
    r"(all[- ]?time\s+high|never been higher|twenty-nine billion|"
    r"\$29\s*billion|second quarter of twenty twenty-three|"
    r"first quarter of twenty twenty-four|according to TransUnion|"
    r"nearing an all[- ]?time)",
    re.I,
)


def main() -> None:
    settings = get_settings()
    wpm = float(getattr(settings, "narrator_wpm", None) or 145)
    db = get_session_factory()()
    p = db.query(ProductionProject).filter_by(id=PID).first()
    if not p:
        raise SystemExit("project missing")
    claims = db.query(ProductionClaim).filter_by(project_id=PID).all()
    keys = _key_map(claims)
    missing = {k for fix in BEAT_FIXES.values() for k in fix["claim_keys"]} - set(keys)
    if missing:
        raise SystemExit(f"missing claim keys: {missing}")

    s = (
        db.query(ProductionScriptRevision)
        .filter_by(project_id=PID)
        .order_by(ProductionScriptRevision.revision_number.desc())
        .first()
    )
    if not s:
        raise SystemExit("no script revision")

    beats = copy.deepcopy(s.beats_json or [])
    fixed_ids: list[str] = []
    for b in beats:
        bid = b.get("id")
        fix = BEAT_FIXES.get(bid)
        if not fix:
            # Drop stale claim refs even on untouched beats
            b["claim_ids"] = [cid for cid in (b.get("claim_ids") or []) if any(cid == v for v in keys.values())]
            continue
        b["narration"] = fix["narration"]
        b["claim_ids"] = [keys[k] for k in fix["claim_keys"]]
        # rough seconds from words
        wc = len(fix["narration"].split())
        b["approx_seconds"] = max(8, int(round(wc / wpm * 60)))
        fixed_ids.append(bid)

    # Scrub titles / thumbs that still claim all-time highs incorrectly
    titles = copy.deepcopy(s.title_options_json or [])
    for t in titles:
        if isinstance(t, dict):
            for field in ("title", "text", "label"):
                if field in t and isinstance(t[field], str):
                    t[field] = re.sub(
                        r"\ball[- ]?time highs?\b",
                        "near-record balances",
                        t[field],
                        flags=re.I,
                    )
        elif isinstance(t, str):
            pass

    word_count = narration_word_count(beats)
    approx = estimate_seconds(word_count, wpm)
    dur = duration_report(
        word_count=word_count,
        narrator_wpm=wpm,
        target_minutes=21.0,
        duration_min_minutes=float(settings.script_duration_min_minutes),
        duration_max_minutes=float(settings.script_duration_max_minutes),
    )

    remaining_bad = [
        b["id"]
        for b in beats
        if _BAD_FACT.search(b.get("narration") or "")
    ]

    pipe = dict(s.script_pipeline_json or {})
    pipe["factual_repair"] = {
        "version": "credit_card_script_facts_v1",
        "fixed_beats": fixed_ids,
        "remaining_bad_pattern_beats": remaining_bad,
        "duration": dur,
    }
    # Clear claim_check that referenced deleted claim ids
    if "claim_check" in pipe:
        pipe["claim_check"] = {
            **(pipe["claim_check"] if isinstance(pipe["claim_check"], dict) else {}),
            "note": "Superseded by factual_repair; re-run Generate Script or claim check for full rematch.",
            "stale": True,
        }

    s.beats_json = beats
    s.title_options_json = titles
    s.word_count = word_count
    s.approx_duration_seconds = approx
    s.script_pipeline_json = pipe
    s.status = "draft"
    p.active_script_revision_id = s.id
    p.script_status = "ready"
    p.status = "script_ready"
    meta = dict(p.metadata_json or {})
    meta["factual_repair"] = pipe["factual_repair"]
    p.metadata_json = meta
    db.commit()

    print(f"repaired rev#{s.revision_number} beats={fixed_ids}")
    print(f"words={word_count} ~{approx}s ({dur['estimated_minutes']} min) remaining_bad={remaining_bad}")
    db.close()


if __name__ == "__main__":
    main()
