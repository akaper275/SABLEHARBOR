import type { Consultation } from "./companyConsultation";
import type { CensusQuery } from "./sourceCensus";
import type { SourcePin } from "./meetingSources";
import { request } from "./api";
export type CensusCommand = {
  command_id: string;
  expected_revision: number;
  kind: "company.census.collect";
  payload: { request_id: string; system_id: string; query: CensusQuery };
};
export type BackgroundInput = {
  command_id: string;
  expected_revision: number;
  kind?: string;
  payload: {
    meeting_id?: string;
    content?: string;
    source_records?: SourcePin[];
    consultation?: Consultation;
    request_id?: string;
    system_id?: string;
    query?: CensusQuery;
    experimental_consent?: boolean;
    input_digest?: string;
    workpaper_ids?: string[];
    selector_id?: string;
    option_id?: string;
    control_id?: string;
    text?: string;
    prior_draft_id?: string;
    variant?: Record<string, unknown>;
  };
};
export type BackgroundCommand<
  TPayload extends Record<string, unknown> = Record<string, unknown>,
> = {
  command_id: string;
  expected_revision: number;
  kind: string;
  payload: TPayload;
};
export function submitBackgroundJob<
  TPayload extends Record<string, unknown> = Record<string, unknown>,
>(engagement: string, command: BackgroundCommand<TPayload>) {
  return request<BackgroundJob>(jobsPath(engagement), "POST", command);
}
export function submitCensusJob(engagement: string, command: CensusCommand) {
  return request<BackgroundJob>(jobsPath(engagement), "POST", command);
}
export type BackgroundJob = {
  kind?: string;
  id: string;
  status:
    | "PENDING"
    | "RUNNING"
    | "COMPLETED"
    | "FAILED"
    | "CONFLICTED"
    | "INTERRUPTED";
  job_revision: number;
  expected_revision: number;
  attempts: number;
  created_at: string;
  updated_at: string;
  result_revision: number | null;
  error_code: string | null;
  error_message: string | null;
};
export function jobAction(job: BackgroundJob): "start" | "retry" | null {
  if (job.status === "PENDING") return "start";
  if (job.status === "FAILED" || job.status === "INTERRUPTED") return "retry";
  return null;
}
export function summarizeBackgroundJobs(jobs: BackgroundJob[]) {
  let running = 0;
  let failed = 0;
  for (const job of jobs) {
    if (job.status === "PENDING" || job.status === "RUNNING") running++;
    else if (
      job.status === "FAILED" ||
      job.status === "INTERRUPTED" ||
      job.status === "CONFLICTED"
    )
      failed++;
  }
  return { running, failed };
}
export function jobKindLabel(kind?: string): string {
  switch (kind) {
    case "company.census.collect":
      return "Source-record census";
    case "review.experimental":
      return "Experimental AI review";
    case "scenario.custom.author":
      return "Custom scenario authoring";
    case "scenario.custom.edit":
      return "Custom scenario correction";
    default:
      return "Meeting reply";
  }
}
export function jobInspectLabel(kind?: string): string {
  switch (kind) {
    case "company.census.collect":
      return "Inspect populations and current engagement";
    case "review.experimental":
      return "Inspect workpapers & review and current engagement";
    case "scenario.custom.author":
    case "scenario.custom.edit":
      return "Inspect kickoff and current engagement";
    default:
      return "Inspect meetings and current engagement";
  }
}
export function jobInputButtonLabel(kind?: string): string {
  switch (kind) {
    case "company.census.collect":
      return "Inspect queued census query";
    case "review.experimental":
      return "Inspect queued AI review";
    case "scenario.custom.author":
    case "scenario.custom.edit":
      return "Inspect queued custom authoring";
    default:
      return "Inspect queued question";
  }
}
export function jobsPath(engagement: string) {
  return `/api/engagements/${encodeURIComponent(engagement)}/jobs`;
}
/** Caller supplies its existing command ID; retries must reuse this envelope unchanged. */
export function submitMeetingJob(
  engagement: string,
  command: {
    command_id: string;
    expected_revision: number;
    kind: "meeting.message";
    payload: {
      meeting_id: string;
      content: string;
      source_records?: SourcePin[];
      consultation?: Consultation;
    };
  },
) {
  return request<BackgroundJob>(jobsPath(engagement), "POST", command);
}
