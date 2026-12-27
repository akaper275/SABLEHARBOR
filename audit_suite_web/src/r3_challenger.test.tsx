import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Bootstrap, Engagement } from "./api";
import { Table } from "./components";
import { formatDateKeyInZone, stepMonth, Timeline } from "./Timeline";
import { TopHeader } from "./UtilityBar";
import { SpeakButton, VoiceInput } from "./Voice";
import { WorkpapersReviewSection } from "./WorkpapersReviewSection";

const baseEngagement: Engagement = {
  id: "ENG-CHALLENGER",
  title: "Challenger Engagement",
  revision: 3,
  discipline: "IT",
  mode: "MESSY",
  phase: "ACTIVE",
  simulated_at: "2027-02-01T02:00:00Z",
  permissions: ["learn", "review", "instruct"],
  scope: {
    programs: ["SOC2"],
    boundaries: ["Corporate"],
    period_start: "2027-01-01",
    period_end: "2027-12-31",
    report_type: "Type 2",
    timezone: "America/Los_Angeles",
  },
  capabilities: {
    work_status: true,
    instructor_reference_library: true,
    bound_instructor_keys: true,
    personal_drafts: true,
    personal_views: true,
    investigation_handoffs: true,
    workpaper_procedure_links: true,
    custom_authoring: true,
    experimental_review: true,
    voice: true,
    background_jobs: true,
  },
  controls: [{ id: "CC-1", title: "Access control", framework: "SOC2" }],
  people: [{ id: "P-1", name: "Morgan Ellis", role: "Owner" }],
  tasks: [],
  requests: [],
  artifacts: [],
  populations: [],
  meetings: [],
  workpapers: [],
  notes: [],
  findings: [],
  reviews: [],
  surveys: [],
  events: [],
  exports: [],
} as unknown as Engagement;

const baseBootstrap: Bootstrap = {
  viewer: { id: "USER-1", display_name: "Tester", roles: ["instructor"] },
  csrf_token: "csrf",
  engagements: [baseEngagement],
  capabilities: {
    personal_views: true,
    visit_checkpoints: true,
    investigation_handoffs: true,
    workspace_contexts: true,
    background_jobs: true,
    bound_instructor_keys: true,
    instructor_reference_library: true,
    instructor_debriefs: true,
    instructor_releases: true,
  },
  background_command_kinds: ["meeting.message"],
  programs: [{ id: "SOC2", name: "SOC 2" }],
  people: baseEngagement.people,
  controls: baseEngagement.controls,
} as unknown as Bootstrap;

describe("R3 Challenger Probes", () => {
  it("Timeline handles Tokyo vs Los Angeles UTC boundary, DST, year wraps, and invalid dates", () => {
    expect(formatDateKeyInZone("2027-01-31T16:00:00Z", "Asia/Tokyo")).toBe("2027-02-01");
    expect(formatDateKeyInZone("2027-02-01T02:00:00Z", "America/Los_Angeles")).toBe("2027-01-31");
    expect(formatDateKeyInZone("2027-03-14T09:30:00Z", "America/Los_Angeles")).toBe("2027-03-14");
    expect(formatDateKeyInZone("not-a-date", "America/Los_Angeles")).toBeNull();
    expect(formatDateKeyInZone("", "UTC")).toBeNull();
    expect(stepMonth({ year: 2027, month: 0 }, -1)).toEqual({ year: 2026, month: 11 });
    expect(stepMonth({ year: 2027, month: 11 }, 1)).toEqual({ year: 2028, month: 0 });

    const html = renderToStaticMarkup(
      createElement(Timeline, {
        current: "not-a-date",
        timezone: "Invalid/Zone",
        rows: [],
      }),
    );
    expect(html).toContain("January 2026");
    expect(html).toContain("UTC");
  });

  it("Regression: TopHeader safely handles invalid/empty scope.timezone and invalid simulated_at without throwing RangeError", () => {
    const badTzEngagement = {
      ...baseEngagement,
      scope: { ...baseEngagement.scope, timezone: "Invalid/Zone" },
    } as unknown as Engagement;
    const html = renderToStaticMarkup(
      createElement(TopHeader, {
        engagement: badTzEngagement,
        section: "calendar",
        setup: false,
        onNavigate: () => {},
      }),
    );
    expect(html).toContain("Simulation date");

    const badDateEngagement = {
      ...baseEngagement,
      simulated_at: "not-a-date",
      scope: { ...baseEngagement.scope, timezone: "" },
    } as unknown as Engagement;
    const html2 = renderToStaticMarkup(
      createElement(TopHeader, {
        engagement: badDateEngagement,
        section: "calendar",
        setup: false,
        onNavigate: () => {},
      }),
    );
    expect(html2).toContain("Simulation date");
  });

  it("SpeakButton disables at 0 and >1500 chars and does not treat missing content as '—' of length 1", () => {
    const emptyHtml = renderToStaticMarkup(
      createElement(SpeakButton, {
        engagement: "ENG-1",
        message: "M-0",
        enabled: true,
        textLength: 0,
      }),
    );
    expect(emptyHtml).toContain("disabled");

    const exactHtml = renderToStaticMarkup(
      createElement(SpeakButton, {
        engagement: "ENG-1",
        message: "M-1",
        enabled: true,
        textLength: 1500,
      }),
    );
    expect(exactHtml).not.toContain("disabled");

    const overHtml = renderToStaticMarkup(
      createElement(SpeakButton, {
        engagement: "ENG-1",
        message: "M-2",
        enabled: true,
        textLength: 1501,
      }),
    );
    expect(overHtml).toContain("disabled");
    expect(overHtml).toContain("1,501 / 1,500 chars max");

    const voiceHtml = renderToStaticMarkup(
      createElement(VoiceInput, {
        engagement: "ENG-1",
        enabled: true,
        hasExistingDraft: true,
        onConfirm: () => {},
      }),
    );
    expect(voiceHtml).toContain("Record a voice draft");
  });

  it("Table renders non-sortable columns without sort button/aria-sort and WorkpapersReviewSection hides keys on auditor desk", () => {
    const tableHtml = renderToStaticMarkup(
      createElement(Table, {
        rows: [{ id: "T-1", title: "Alpha" }],
        columns: [
          { key: "inspect", label: "Inspect", sortable: false, render: () => "View" },
          { key: "title", label: "Title" },
        ],
      }),
    );
    expect(tableHtml).not.toContain("Sort by Inspect");
    expect(tableHtml).toContain('aria-sort="none"');

    const revHtml = renderToStaticMarkup(
      createElement(WorkpapersReviewSection, {
        active: true,
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        busy: false,
        sourceContext: "ctx",
        reviewDesk: "auditor",
        onReviewDeskChange: () => {},
        referenceSelection: null,
        onReferenceSelectionChange: () => {},
        uploadKind: "workpaper",
        setUploadKind: () => {},
        uploadLink: "",
        setUploadLink: () => {},
        uploadRef: { current: null },
        onUpload: async () => {},
        onRun: () => {},
        onEdit: () => {},
        onDetail: () => {},
        onOpenEngagement: async () => {},
        onOpenExperimentalConsent: () => {},
      }),
    );
    expect(revHtml).not.toContain("Reveal bound answer key");
    expect(revHtml).not.toContain("Reveal instructor source archive");
  });
});
