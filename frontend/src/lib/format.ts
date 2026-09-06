export function fmtInt(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return new Intl.NumberFormat("en-US").format(n);
}

export function fmtRatio(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(2)}×`;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  return fmtTimestamp(seconds);
}

export function fmtTimestamp(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

export function bucketLabel(bucket: string | null): string {
  if (!bucket) return "—";
  return bucket.replaceAll("_", " ");
}

export function bucketClass(bucket: string | null): string {
  switch (bucket) {
    case "breakout":
    case "major_outlier":
      return "text-amber";
    case "strong":
      return "text-moss";
    case "severe_underperformer":
    case "underperformer":
      return "text-rust";
    default:
      return "text-paper/80";
  }
}

export function fmtUsd(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n === 0) return "$0";
  if (n < 0.01) return `$${n.toFixed(5)}`;
  return `$${n.toFixed(4)}`;
}

export function qualityClass(bucket: string | null | undefined): string {
  switch (bucket) {
    case "excellent":
    case "good":
    case "usable":
    case "complete":
    case "collected":
    case "completed":
      return "text-moss";
    case "pending":
    case "retrying":
      return "text-amber";
    case "running":
      return "text-amber";
    case "poor":
    case "failed":
      return "text-rust";
    case "unavailable":
    case "missing":
    case "comments_disabled":
      return "text-mute";
    default:
      return "text-paper/80";
  }
}
