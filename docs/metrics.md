# Metrics

All formulas below are **derived metrics**, never YouTube official analytics.

`calculation_version` for Phase 1: `perf_v1`.

## Duration

ISO 8601 `contentDetails.duration` (e.g. `PT12M3S`) → seconds. Invalid / missing → NULL video, skipped for numeric stats.

`is_short` ⇔ `duration_seconds IS NOT NULL AND duration_seconds <= 60`.

Default baselines use long-form only (`is_short = false`).

## Age

`age_in_days = max(0, floor((collected_at - published_at) / 1 day))`

`views_per_day = view_count / max(age_in_days, 1)`

Buckets:

| Bucket | Days |
|---|---|
| 0-7d | 0–7 |
| 8-30d | 8–30 |
| 31-90d | 31–90 |
| 91-180d | 91–180 |
| 181-365d | 181–365 |
| 1-2y | 366–730 |
| 2y+ | 731+ |

Age-bucket relative performance:

`view_count / median(view_count of same channel, same bucket, long-form)`

If the bucket has fewer than `MIN_BUCKET_N` (default 5) videos, this field is NULL (not a fake global median).

## Title heuristics

Deterministic, language-biased to English finance titles:

- `title_length`, `title_word_count`
- number: `\d`
- currency: `$ € £ ¥` or `\d+\s*(k|m|b|million|billion)`
- question: `?` or leading who/what/why/how/when/where/is/are/can/should/will
- negative / positive lexicons (see `app/metrics/titles.py`)

These are **not** title-formula AI classifications.

## Engagement proxies

If `view_count` is 0 or NULL, per-1000 rates are NULL.

```
likes_per_1000_views = 1000 * like_count / view_count
comments_per_1000_views = 1000 * comment_count / view_count
engagement_proxy = 1000 * (coalesce(like_count,0) + coalesce(comment_count,0)) / view_count
```

`engagement_proxy` uses 0 for missing likes/comments **only inside this proxy**, and the UI labels it as a proxy with possible undercount. Raw like/comment columns stay NULL.

## Relative performance

Reference group median views `m`. If `m` is NULL or 0, relative_performance is NULL.

`relative_performance = view_count / m`

Default `m` = median views of the channel’s long-form videos with non-NULL view_count.

`previous_20` = median of the 20 long-form videos with `published_at` strictly before this video (not a sliding window that includes the video itself).

## Robust statistics

- mean, sample stddev (`ddof=1`) when n ≥ 2 else NULL
- percentile rank: percentage of **other** long-form videos with views ≤ this video’s views (average rank if ties)
- MAD = median(|x − median|)
- robust z = `0.6745 * (x − median) / MAD` if MAD > 0 else NULL
- z-score = `(x − mean) / std` if std > 0 else NULL

## Performance buckets (configurable)

| Bucket | Relative performance |
|---|---|
| severe_underperformer | < 0.5 |
| underperformer | 0.5 – < 0.8 |
| normal | 0.8 – < 1.25 |
| strong | 1.25 – < 2 |
| major_outlier | 2 – < 4 |
| breakout | ≥ 4 |

Subscriber ratio (`views / subscribers`) may be displayed as a **secondary** derived metric. It is not used for ranking or buckets.

## Rolling median

Used for `previous_N` groups. Sorted by `published_at` ascending, take up to N predecessors, median of their current `view_count`. Videos without N predecessors still get a median over the smaller set if `n >= 3`; otherwise NULL.

## What we will never compute

CTR, average view duration, retention, RPM, impressions, unique viewers. Those require YouTube Analytics (channel owner OAuth), which this product does not have for competitors.
