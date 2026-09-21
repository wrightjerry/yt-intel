import assert from "node:assert/strict";
import { test } from "node:test";
import { audiencePollPlan } from "./audienceWatch.ts";

test("reloads demand when the cluster job has just finished", () => {
  const plan = audiencePollPlan({
    jobs: [{ status: "completed" }],
    tab: "demand",
  });
  assert.equal(plan.keepWatching, false);
  assert.equal(plan.reloadDemand, true);
});

test("keeps watching and reloads demand while the cluster job runs", () => {
  const plan = audiencePollPlan({
    jobs: [{ status: "running" }],
    tab: "demand",
  });
  assert.equal(plan.keepWatching, true);
  assert.equal(plan.reloadDemand, true);
});

test("reloads insights comments when classify jobs finish", () => {
  const plan = audiencePollPlan({
    jobs: [{ status: "completed" }],
    tab: "insights",
    videoId: "vid-1",
  });
  assert.equal(plan.keepWatching, false);
  assert.equal(plan.reloadInsights, true);
});

test("does not reload demand while watching the Collect tab", () => {
  const plan = audiencePollPlan({
    jobs: [{ status: "completed" }],
    tab: "collect",
  });
  assert.equal(plan.reloadDemand, false);
  assert.equal(plan.reloadInsights, false);
});
