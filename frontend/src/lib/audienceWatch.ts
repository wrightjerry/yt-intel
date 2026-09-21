export type AudienceWatchTab = "collect" | "insights" | "demand";

const OPEN_JOB = new Set(["pending", "running", "retrying"]);

export function jobsAreOpen(jobs: { status: string }[]): boolean {
  return jobs.some((j) => OPEN_JOB.has(j.status));
}

/** What a successful Audience job-poll tick should do. */
export function audiencePollPlan(opts: {
  jobs: { status: string }[];
  tab: AudienceWatchTab;
  videoId?: string;
}): { keepWatching: boolean; reloadDemand: boolean; reloadInsights: boolean } {
  return {
    keepWatching: jobsAreOpen(opts.jobs),
    // Reload on the completion tick too — otherwise Demand/Insights stay empty until a full page reload.
    reloadDemand: opts.tab === "demand",
    reloadInsights: opts.tab === "insights" && Boolean(opts.videoId),
  };
}
