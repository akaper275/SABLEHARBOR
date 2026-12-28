import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Bootstrap, Engagement, Row } from "./api";
import BoundInstructorKey from "./BoundInstructorKey";
import { Detail, DigestPin, Table } from "./components";
import { ConversationProvenance } from "./ConversationProvenance";
import InstructorKey from "./InstructorKey";
import { MeetingWorkspace } from "./MeetingWorkspace";
import { RecordDetailModal } from "./RecordDetailModal";
import ReviewDialog from "./ReviewDialog";
import Setup from "./Setup";
import { UtilityBar } from "./UtilityBar";
import { SpeakButton, VoiceInput } from "./Voice";
import { WorkpapersReviewSection } from "./WorkpapersReviewSection";

const sha = "a".repeat(64);
const baseEngagement: Engagement = {
  id: "ENG-R3",
  title: "R3 UX Verification Engagement",
  revision: 5,
  discipline: "IT",
  mode: "MESSY",
  phase: "ACTIVE",
  simulated_at: "2027-02-01T02:00:00Z",
  permissions: ["learn", "review", "instruct"],
  scope: {
    programs: ["SOC2"],
    boundaries: ["Corporate shared services"],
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
  tasks: [{ id: "T-1", title: "Inspect logs", status: "IN_PROGRESS", control_id: "CC-1" }],
  requests: [
    { id: "PBC-1", title: "Access list", status: "DELIVERED", unread: true },
    { id: "PBC-2", title: "Change tickets", status: "DELIVERED", unread: true },
  ],
  artifacts: [{ id: "A-1", name: "access.csv", sha256: sha, status: "AVAILABLE" }],
  populations: [],
  meetings: [
    {
      id: "M-1",
      title: "Walkthrough",
      status: "OPEN",
      messages: [
        { id: "MSG-1", speaker: "COMPANY", text: "Short reply." },
        { id: "MSG-2", speaker: "COMPANY", text: "x".repeat(1600) },
      ],
    },
  ],
  workpapers: [{ id: "WP-1", title: "Access testing", versions: [{ id: "WP-1:v1", version: 1, text: "Tested." }] }],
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
  background_command_kinds: [
    "meeting.message",
    "company.census.collect",
    "review.experimental",
    "scenario.custom.author",
    "scenario.custom.edit",
  ],
  programs: [{ id: "SOC2", name: "SOC 2" }],
  people: baseEngagement.people,
  controls: baseEngagement.controls,
} as unknown as Bootstrap;

describe("R3 P0/P1/P2 UI contracts", () => {
  it("P0-1: UtilityBar renders live job status counts and preserves exact summary span", () => {
    const html = renderToStaticMarkup(
      createElement(UtilityBar, {
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        detail: null,
        bgJobs: [
          { id: "J1", kind: "meeting.message", status: "RUNNING", job_revision: 1, expected_revision: 5, attempts: 1, created_at: "", updated_at: "", result_revision: null, error_code: null, error_message: null },
          { id: "J2", kind: "review.experimental", status: "FAILED", job_revision: 1, expected_revision: 5, attempts: 1, created_at: "", updated_at: "", result_revision: null, error_code: "INFERENCE_UNAVAILABLE", error_message: "Unavailable" },
        ],
        bgPollTrigger: 1,
        savedViewsPanel: null,
        checkpointPanel: null,
        handoffsPanel: null,
        onDetail: () => {},
        onOpenSearchHit: () => {},
        onBgJobsChange: () => {},
        onInspectBackground: () => {},
        onBackgroundCompleted: () => {},
      }),
    );
    expect(html).toContain("<span>Company replies and background work</span>");
    expect(html).toContain("1 running · 1 failed");
  });

  it("P0-1: MeetingWorkspace shows inline Awaiting company reply placeholder only for active meeting job", () => {
    const activeHtml = renderToStaticMarkup(
      createElement(MeetingWorkspace, {
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        section: "meetings",
        activeMeeting: baseEngagement.meetings[0],
        message: "",
        busy: false,
        bgJobs: [
          { id: "J1", kind: "meeting.message", status: "RUNNING", job_revision: 1, expected_revision: 5, attempts: 1, created_at: "", updated_at: "", result_revision: null, error_code: null, error_message: null },
        ],
        submittedMeetingJobs: { J1: "M-1" },
        selectedSources: [],
        selectedConsultation: null,
        sourceSelectionKey: "k",
        sourceContext: "ctx",
        pendingSend: { current: null },
        onSelectMeeting: () => {},
        onMessageChange: () => {},
        onVoiceConfirm: () => {},
        onSourcesChange: () => {},
        onConsultationChange: () => {},
        onSubmitMessage: async () => {},
        onRestorePending: () => {},
        onClearPending: () => {},
        onDetail: () => {},
        onRun: () => {},
      }),
    );
    expect(activeHtml).toContain("Awaiting company reply…");

    const otherMeetingHtml = renderToStaticMarkup(
      createElement(MeetingWorkspace, {
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        section: "meetings",
        activeMeeting: baseEngagement.meetings[0],
        message: "",
        busy: false,
        bgJobs: [
          { id: "J1", kind: "meeting.message", status: "RUNNING", job_revision: 1, expected_revision: 5, attempts: 1, created_at: "", updated_at: "", result_revision: null, error_code: null, error_message: null },
        ],
        submittedMeetingJobs: { J1: "M-OTHER" },
        selectedSources: [],
        selectedConsultation: null,
        sourceSelectionKey: "k",
        sourceContext: "ctx",
        pendingSend: { current: null },
        onSelectMeeting: () => {},
        onMessageChange: () => {},
        onVoiceConfirm: () => {},
        onSourcesChange: () => {},
        onConsultationChange: () => {},
        onSubmitMessage: async () => {},
        onRestorePending: () => {},
        onClearPending: () => {},
        onDetail: () => {},
        onRun: () => {},
      }),
    );
    expect(otherMeetingHtml).not.toContain("Awaiting company reply…");
  });

  it("P0-4: WorkpapersReviewSection defaults to Auditor workpapers and BoundInstructorKey/InstructorKey gate reveals", () => {
    const auditorHtml = renderToStaticMarkup(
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
    expect(auditorHtml).toContain("Auditor workpapers");
    expect(auditorHtml).toContain("INSTRUCTOR ONLY · ANSWER KEYS");
    expect(auditorHtml).toContain("New structured workpaper");
    expect(auditorHtml).not.toContain("Reveal bound answer key");

    const boundGate = renderToStaticMarkup(
      createElement(BoundInstructorKey, {
        engagement: baseEngagement,
        viewerId: "USER-1",
      }),
    );
    expect(boundGate).toContain("Reveal bound answer key");
    expect(boundGate).not.toContain("Authored issue index");

    const archiveGate = renderToStaticMarkup(
      createElement(InstructorKey, {
        engagement: baseEngagement,
        viewerId: "USER-1",
      }),
    );
    expect(archiveGate).toContain("Reveal instructor source archive");
  });

  it("P2-1: SpeakButton enforces >1500 char guard and VoiceInput renders local speech controls", () => {
    const okHtml = renderToStaticMarkup(
      createElement(SpeakButton, {
        engagement: "ENG-R3",
        message: "MSG-1",
        enabled: true,
        textLength: 1500,
      }),
    );
    expect(okHtml).not.toContain("disabled");
    expect(okHtml).not.toContain("Too long for local speech");

    const tooLongHtml = renderToStaticMarkup(
      createElement(SpeakButton, {
        engagement: "ENG-R3",
        message: "MSG-2",
        enabled: true,
        textLength: 1501,
      }),
    );
    expect(tooLongHtml).toContain("disabled");
    expect(tooLongHtml).toContain("1,501 / 1,500 chars max");

    const voiceHtml = renderToStaticMarkup(
      createElement(VoiceInput, {
        engagement: "ENG-R3",
        enabled: true,
        hasExistingDraft: true,
        onConfirm: () => {},
      }),
    );
    expect(voiceHtml).toContain("Record a voice draft");
  });

  it("P1-1: RecordDetailModal renders single Bookmark or share this record toggle instead of 3 uncollapsed panels", () => {
    const html = renderToStaticMarkup(
      createElement(RecordDetailModal, {
        detail: { kind: "workpaper", row: baseEngagement.workpapers[0] as Row },
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        detailRead: { key: "k", busy: false, error: "" },
        detailCurrent: { current: { engagement: baseEngagement, detail: null, viewer: "USER-1" } },
        sourceContext: "ctx",
        busy: false,
        selectedViewReference: {
          kind: "workpaper",
          id: "WP-1",
          version: 1,
        },
        savedViewsPanel: createElement("div", null, "SAVED_VIEW_BODY"),
        handoffsPanel: createElement("div", null, "HANDOFF_BODY"),
        onClose: () => {},
        onEdit: () => {},
        onRun: () => {},
        onDetail: () => {},
        onNavigate: () => {},
        onError: () => {},
        onBusyChange: () => {},
        onEvidenceHandoff: () => {},
      }),
    );
    expect(html).toContain("Bookmark or share this record");
    expect(html).toContain("SAVED_VIEW_BODY");
    expect(html).toContain("HANDOFF_BODY");
  });

  it("P1-3 & P1-4: Table sets aria-sort/sortable=false and Detail tucks digests into collapsed provenance footer", () => {
    const tableHtml = renderToStaticMarkup(
      createElement(Table, {
        rows: [{ id: "T-1", title: "Inspect", owner: "Morgan" }],
        columns: [
          { key: "id", label: "Task" },
          { key: "inspect", label: "Action", sortable: false, render: () => "Open" },
        ],
      }),
    );
    expect(tableHtml).toContain('aria-sort="none"');
    expect(tableHtml).toContain("Sort by Task");
    expect(tableHtml).not.toContain("Sort by Action");

    const detailHtml = renderToStaticMarkup(
      createElement(
        Detail,
        {
          title: "Artifact A-1",
          row: {
            id: "A-1",
            title: "Access ledger",
            sha256: sha,
            recorded_at: "2027-02-01T00:00:00Z",
          },
          onClose: () => {},
        },
        createElement("button", { type: "button" }, "Primary Action"),
      ),
    );
    expect(detailHtml).toContain("Provenance, digests &amp; record metadata");
    expect(detailHtml.indexOf("Access ledger")).toBeLessThan(
      detailHtml.indexOf("Primary Action"),
    );
    expect(detailHtml.indexOf("Primary Action")).toBeLessThan(
      detailHtml.indexOf("Provenance, digests &amp; record metadata"),
    );

    const pinHtml = renderToStaticMarkup(
      createElement(DigestPin, { label: "sha256", value: sha }),
    );
    expect(pinHtml).toContain(`${sha.slice(0, 12)}…${sha.slice(-8)}`);
  });

  it("P1-5: Setup starts on Discipline & mode (01) with step navigation", () => {
    const html = renderToStaticMarkup(
      createElement(Setup, {
        bootstrap: baseBootstrap,
        busy: false,
        onCreate: async () => {},
        onCancel: () => {},
      }),
    );
    expect(html).toContain("Scenario configuration");
    expect(html).toContain("Continue");
  });

  it("P2-2 & P2-3: ReviewDialog condenses disclosures and ConversationProvenance renders clickable citations", () => {
    const revHtml = renderToStaticMarkup(
      createElement(ReviewDialog, {
        engagement: baseEngagement,
        bootstrap: baseBootstrap,
        busy: false,
        onCommand: async () => undefined,
        onClose: () => {},
      }),
    );
    expect(revHtml).toContain("No whole-audit grade is produced");
    expect(revHtml).toContain("Model scope &amp; channel separation");

    const provHtml = renderToStaticMarkup(
      createElement(ConversationProvenance, {
        engagement: baseEngagement,
        message: {
          id: "M1:R1",
          speaker: "COMPANY",
          source_refs: ["A-1", "EXTERNAL-999"],
          source_records: [],
        },
        onPreview: () => {},
      }),
    );
    expect(provHtml).toContain("A-1 · access.csv");
    expect(provHtml).toContain("EXTERNAL-999");
    expect(provHtml).toContain("(not retained in workspace)");
  });
});
