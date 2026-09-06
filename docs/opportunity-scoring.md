# Opportunity scoring

**Not implemented in Phase 1.**

Target contract (Phase 7):

```
OpportunityScore =
  Demand
  + Outlier Evidence
  + Comment Demand
  + Freshness Gap
  + Coverage Gap
  + Cross-Channel Validation
  + Evergreen Potential
  − Competition Saturation
  − Research Risk
  − Production Difficulty
```

Each component stored separately, then min-max normalized to 0–100. The model may **explain** components; it may not invent the number.

Evidence rows (`opportunity_evidence`) must point at video IDs, comment cluster IDs, or metric summaries. An opportunity without evidence is invalid.

This is a research suggestion, not a recommendation to publish.
