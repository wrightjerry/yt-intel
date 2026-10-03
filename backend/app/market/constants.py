from __future__ import annotations

TAXONOMY_VERSION = "cross_channel_taxonomy_v1"

COHORT_MARKET_LEADER = "market_leader"
COHORT_EMERGING = "emerging_challenger"
COHORT_CONTROL = "control"

COHORT_VALUES = frozenset(
    {COHORT_MARKET_LEADER, COHORT_EMERGING, COHORT_CONTROL}
)
