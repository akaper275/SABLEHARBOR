import { describe, it, expect } from "vitest";
import {
  jobAction,
  jobInputButtonLabel,
  jobInspectLabel,
  jobKindLabel,
  jobsPath,
  summarizeBackgroundJobs,
} from "./backgroundWork";
import type { BackgroundJob } from "./backgroundWork";
describe("background recovery", () => {
  it("never retries completed, running or conflicted commands", () => {
    for (const status of ["COMPLETED", "RUNNING", "CONFLICTED"] as const)
      expect(jobAction({ status } as BackgroundJob)).toBeNull();
  });
  it("requires distinct pending start and explicit interrupted retry", () => {
    expect(jobAction({ status: "PENDING" } as BackgroundJob)).toBe("start");
    for (const status of ["FAILED", "INTERRUPTED"] as const)
      expect(jobAction({ status } as BackgroundJob)).toBe("retry");
  });
  it("encodes exact engagement path", () =>
    expect(jobsPath("a/b")).toBe("/api/engagements/a%2Fb/jobs"));
  it("summarizes active and failed jobs for panel header badges", () => {
    expect(
      summarizeBackgroundJobs([
        { status: "PENDING" } as BackgroundJob,
        { status: "RUNNING" } as BackgroundJob,
        { status: "COMPLETED" } as BackgroundJob,
        { status: "FAILED" } as BackgroundJob,
        { status: "INTERRUPTED" } as BackgroundJob,
        { status: "CONFLICTED" } as BackgroundJob,
      ]),
    ).toEqual({ running: 2, failed: 3 });
  });
  it("formats labels for review and custom authoring background kinds", () => {
    expect(jobKindLabel("review.experimental")).toBe("Experimental AI review");
    expect(jobInspectLabel("review.experimental")).toBe(
      "Inspect workpapers & review and current engagement",
    );
    expect(jobInputButtonLabel("review.experimental")).toBe(
      "Inspect queued AI review",
    );
    expect(jobKindLabel("scenario.custom.author")).toBe(
      "Custom scenario authoring",
    );
    expect(jobKindLabel("scenario.custom.edit")).toBe(
      "Custom scenario correction",
    );
    expect(jobInspectLabel("scenario.custom.author")).toBe(
      "Inspect kickoff and current engagement",
    );
    expect(jobInputButtonLabel("scenario.custom.edit")).toBe(
      "Inspect queued custom authoring",
    );
  });
});
