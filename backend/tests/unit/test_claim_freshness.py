"""Unit tests for Phase 8A claim freshness classification."""

from app.production.constants import (
    FRESH_CLASS_CURRENT_STAT,
    FRESH_CLASS_HISTORICAL,
    FRESH_CLASS_POLICY,
    FRESH_CLASS_RECORD,
)
from app.production.freshness import classify_freshness_class


def test_classify_record_claim():
    assert (
        classify_freshness_class("Credit card debt hit an all-time high of $1.26 trillion.")
        == FRESH_CLASS_RECORD
    )
    assert (
        classify_freshness_class(
            "Credit card debt has risen to $1.26 trillion, nearing an all-time record."
        )
        == FRESH_CLASS_RECORD
    )


def test_classify_current_statistic():
    assert (
        classify_freshness_class(
            "Consumers added roughly $29 billion in credit card debt during the second quarter of this year."
        )
        == FRESH_CLASS_CURRENT_STAT
    )


def test_classify_policy_proposal():
    cls = classify_freshness_class(
        "Imagine if credit card statements clearly showed how long it would take to pay off a balance."
    )
    assert cls == FRESH_CLASS_POLICY


def test_classify_historical():
    assert (
        classify_freshness_class("Credit cards became widespread in the 20th century.")
        == FRESH_CLASS_HISTORICAL
    )
