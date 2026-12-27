import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  command,
  human,
  newWorkpaperVersion,
  normalize,
  request,
  setCSRF,
  str,
  workpaperVersions,
  type Bootstrap,
  type Engagement,
  type Row,
} from "./api";
import { inspectionSubmission } from "./artifactInspection";
import { submitMeetingJob, type BackgroundJob } from "./backgroundWork";
import CompanySources from "./CompanySources";
import {
  ActionForm,
  Badge,
  Empty,
  Table,
  type Action,
  type Field,
} from "./components";
import { compatibleWorkpaperValues, supports } from "./compatibility";
import {
  resolveConsultationMessage,
  sameConsultation,
  validConsultation,
  type Consultation,
} from "./companyConsultation";
import { ControlsSection } from "./ControlsSection";
import CustomAuthoring from "./CustomAuthoring";
import {
  createDraftStore,
  draftSourceBasis,
  type DraftKey,
} from "./draftContext";
import { evidenceContextKey, recordedEvidenceContext } from "./evidenceContext";
import { FindingsSection } from "./FindingsSection";
import { InvestigationHandoffs } from "./InvestigationHandoffs";
import { Login } from "./LoginView";
import { samePins, type SourcePin } from "./meetingSources";
import {
  MeetingWorkspace,
  type PendingSendRecord,
} from "./MeetingWorkspace";
import {
  createNavigationMemory,
  parseWorkspaceLink,
  workspaceLink,
} from "./navigation";
import { NotesSection } from "./NotesSection";
import OriginalComparison from "./OriginalComparison";
import { PbcSection } from "./PbcSection";
import { lineageReference } from "./populationLineage";
import { PopulationsSection } from "./PopulationsSection";
import { RecordDetailModal } from "./RecordDetailModal";
import { RequestReadBatch } from "./RequestReadBatch";
import { resolveRelatedWork } from "./relatedWork";
import RetainedPanel from "./RetainedPanel";
import ReviewDialog from "./ReviewDialog";
import { SavedViews, type SavedViewsProps } from "./SavedViews";
import Setup from "./Setup";
import SourceRecordCensus from "./SourceRecordCensus";
import { TableWorkspace } from "./TableWorkspace";
import { Timeline } from "./Timeline";
import {
  formatSimulationTimestamp,
  RailSidebar,
  TopHeader,
  UtilityBar,
  WorkspaceOrientation,
} from "./UtilityBar";
import { VisitCheckpoint } from "./VisitCheckpoint";
import { WorkpaperSupport } from "./WorkpaperSupport";
import { appendEvidenceReference } from "./workpaperSupport";
import {
  WorkpapersReviewSection,
  type ReviewDeskMode,
} from "./WorkpapersReviewSection";
import {
  deferredPaper,
  loadWorkspaceDetail,
  paperVersion,
  workspaceContext,
} from "./workspaceDetail";
import {
  detailRequestKey,
  f,
  getSelectedViewReference,
  linked,
  savedReferenceSections,
  sections,
  select,
  type DetailContext,
  type Section,
} from "./workspaceHelpers";
import type { SavedViewNavigation } from "./savedViews";

export default function App() {
  const [referenceSelection, setReferenceSelection] = useState<{
    engagementId: string;
    viewerId: string;
    revision: number;
    currentId?: string;
    legacyId?: string;
  } | null>(null);
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null),
    [engagement, setEngagement] = useState<Engagement | null>(null),
    [section, setSection] = useState<Section>("kickoff"),
    [reviewDesk, setReviewDesk] = useState<ReviewDeskMode>("auditor"),
    [setup, setSetup] = useState(false),
    [unauthorized, setUnauthorized] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [action, setAction] = useState<Action | null>(null),
    [detail, setDetail] = useState<DetailContext | null>(null),
    [meetingId, setMeetingId] = useState(""),
    [message, setMessage] = useState(""),
    [query, setQuery] = useState(""),
    [framework, setFramework] = useState("all"),
    [gapTaskId, setGapTaskId] = useState<string | null>(null),
    [uploadKind, setUploadKind] = useState("workpaper"),
    [uploadLink, setUploadLink] = useState(""),
    [experimentalConsent, setExperimentalConsent] = useState(false),
    [bgPollTrigger, setBgPollTrigger] = useState(0),
    [bgJobs, setBgJobs] = useState<BackgroundJob[]>([]),
    [submittedMeetingJobs, setSubmittedMeetingJobs] = useState<
      Record<string, string>
    >({});
  const [evidenceHandoff, setEvidenceHandoff] = useState<{
    key: string;
    artifactId: string;
    detail: DetailContext;
  } | null>(null);
  const contextPreviewOpener = useRef<{
    element: HTMLElement;
    context: string;
  } | null>(null);
  const gapOpener = useRef<{
    element: HTMLButtonElement;
    context: string;
  } | null>(null);
  const uploadRef = useRef<HTMLInputElement>(null);
  const navigationMemory = useRef(createNavigationMemory());
  const draftStore = useRef(createDraftStore());
  const navigationEpoch = useRef(0);
  const authorizedContext = useRef("");
  const currentEngagement = useRef<string | null>(null);
  const detailCurrent = useRef({
    engagement,
    detail,
    viewer: bootstrap?.viewer.id ?? "",
  });
  detailCurrent.current = {
    engagement,
    detail,
    viewer: bootstrap?.viewer.id ?? "",
  };
  const [detailRead, setDetailRead] = useState({
    key: "",
    busy: false,
    error: "",
  });
  const [sourceSelection, setSourceSelection] = useState<{
    key: string;
    pins: SourcePin[];
  }>({ key: "", pins: [] });
  const [consultationSelection, setConsultationSelection] = useState<{
    key: string;
    value: Consultation | null;
  }>({ key: "", value: null });
  const activeMeeting =
    engagement?.meetings.find((m) => m.id === meetingId) ??
    engagement?.meetings.find((m) => m.kind === "kickoff") ??
    engagement?.meetings[0];
  const sourceContext = JSON.stringify([
    bootstrap?.viewer.id,
    engagement?.id,
    engagement?.scope,
    engagement?.permissions,
    engagement?.company_source_binding,
    engagement?.evidence_acquisition,
    engagement?.simulated_at,
  ]);
  const gapContext = useRef(sourceContext);
  useEffect(() => {
    if (gapContext.current !== sourceContext) {
      setGapTaskId(null);
      gapOpener.current = null;
    }
    gapContext.current = sourceContext;
  }, [sourceContext]);
  function closeGap() {
    setGapTaskId(null);
    const opener = gapOpener.current;
    gapOpener.current = null;
    if (opener?.context !== sourceContext) return;
    requestAnimationFrame(() => {
      if (
        opener.element.isConnected &&
        !opener.element.closest("[hidden], [inert]")
      )
        opener.element.focus();
    });
  }
  useEffect(() => {
    if (detail) return;
    const opener = contextPreviewOpener.current;
    contextPreviewOpener.current = null;
    if (opener?.context !== sourceContext) return;
    const frame = requestAnimationFrame(() => {
      if (
        opener.element.isConnected &&
        !opener.element.closest("[hidden], [inert]")
      )
        opener.element.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [detail, sourceContext]);
  function rememberContextPreviewOpener(element = document.activeElement) {
    if (
      element instanceof HTMLElement &&
      element.closest("[data-retained-contexts]")
    )
      contextPreviewOpener.current = { element, context: sourceContext };
  }
  const meetingSourceKey = (meeting: Row | undefined) =>
    JSON.stringify([sourceContext, meeting?.id, meeting?.person_id]);
  const sourceSelectionKey = meetingSourceKey(activeMeeting);
  useEffect(() => {
    setSourceSelection((old) =>
      old.key === sourceSelectionKey
        ? old
        : { key: sourceSelectionKey, pins: [] },
    );
    setConsultationSelection((old) =>
      old.key === sourceSelectionKey
        ? old
        : { key: sourceSelectionKey, value: null },
    );
  }, [sourceSelectionKey]);
  const pendingSend = useRef<PendingSendRecord | null>(null);
  const listPosition = useRef({ section, query, framework });
  listPosition.current = { section, query, framework };
  function savePosition() {
    const current = listPosition.current;
    navigationMemory.current.save(current.section, {
      query: current.query,
      framework: current.framework,
      scrollTop: window.scrollY,
    });
  }
  function restorePosition(next: Section) {
    const saved = navigationMemory.current.restore(next);
    setSection(next);
    setQuery(saved.query);
    setFramework(saved.framework);
    requestAnimationFrame(() => window.scrollTo(0, saved.scrollTop));
  }
  const clearContext = useCallback(() => {
    pendingSend.current = null;
    setEvidenceHandoff(null);
    setSourceSelection({ key: "", pins: [] });
    setConsultationSelection({ key: "", value: null });
    navigationMemory.current.clear();
    draftStore.current.clear();
    authorizedContext.current = "";
    currentEngagement.current = null;
    setEngagement(null);
    setDetail(null);
    setAction(null);
    setMeetingId("");
    setMessage("");
    setUploadLink("");
    setUploadKind("workpaper");
    setExperimentalConsent(false);
    setReviewDesk("auditor");
    setBgJobs([]);
    setSubmittedMeetingJobs({});
    setBgPollTrigger(0);
    setQuery("");
    setFramework("all");
    setGapTaskId(null);
    gapOpener.current = null;
    setNotice("");
    setBusy(false);
    setSetup(false);
    if (uploadRef.current) uploadRef.current.value = "";
  }, []);
  const load = useCallback(async () => {
    const epoch = ++navigationEpoch.current;
    const search = location.search;
    const id = new URLSearchParams(search).get("engagement");
    if (id !== currentEngagement.current) clearContext();
    try {
      const b = await request<Bootstrap>("/api/bootstrap");
      if (epoch !== navigationEpoch.current || search !== location.search)
        return;
      setCSRF(b.csrf_token);
      setBootstrap(b);
      setUnauthorized(false);
      setError("");
      const fetched = id
        ? normalize(
            await request<Engagement>(
              `/api/engagements/${encodeURIComponent(id)}`,
            ),
          )
        : null;
      if (epoch !== navigationEpoch.current || search !== location.search)
        return;
      const resolved = parseWorkspaceLink(search, fetched);
      if (resolved.status !== "ready" || !fetched) {
        clearContext();
        if (resolved.status === "unavailable")
          setError(
            "This workspace link is unavailable. Return to engagements to choose accessible work.",
          );
        return;
      }
      currentEngagement.current = fetched.id;
      navigationMemory.current.activate(fetched, b.viewer);
      setEngagement(fetched);
      setSetup(false);
      const saved = navigationMemory.current.restore(resolved.location.section);
      setSection(resolved.location.section);
      setQuery(saved.query);
      setFramework(saved.framework);
      setDetail(null);
      if (resolved.location.object) {
        const object = resolved.location.object;
        const singular: Record<string, string> = {
          people: "person",
          controls: "control",
          tasks: "task",
          requests: "request",
          artifacts: "artifact",
          populations: "population",
          selections: "selection",
          findings: "finding",
          workpapers: "workpaper",
          reviews: "review",
          meetings: "meeting",
          notes: "note",
          calendar: "calendar",
        };
        setDetail({
          row: fetched[object.kind].find((row) => row.id === object.id)!,
          kind: singular[object.kind],
        });
      }
      requestAnimationFrame(() => {
        if (epoch === navigationEpoch.current && search === location.search)
          window.scrollTo(0, saved.scrollTop);
      });
    } catch (e) {
      if (epoch !== navigationEpoch.current || search !== location.search)
        return;
      clearContext();
      if (e instanceof ApiError && e.status === 401) setUnauthorized(true);
      else setError((e as Error).message);
    }
  }, [clearContext]);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    const fn = () => {
      savePosition();
      void load();
    };
    window.addEventListener("popstate", fn);
    return () => window.removeEventListener("popstate", fn);
  }, [load]);
  useEffect(() => {
    if (!engagement || !bootstrap) return;
    const contextKey = JSON.stringify([
      bootstrap.viewer.id,
      [...bootstrap.viewer.roles].sort(),
      engagement.id,
      [...(engagement.permissions ?? [])].sort(),
      engagement.scope,
    ]);
    if (authorizedContext.current && authorizedContext.current !== contextKey) {
      ++navigationEpoch.current;
      setEvidenceHandoff(null);
      setAction(null);
      setDetail(null);
      setMessage("");
      setMeetingId("");
      setUploadLink("");
      setExperimentalConsent(false);
      setReviewDesk("auditor");
      setBgJobs([]);
      setSubmittedMeetingJobs({});
      setBgPollTrigger(0);
      setQuery("");
      setFramework("all");
      setGapTaskId(null);
      gapOpener.current = null;
      setBusy(false);
    }
    authorizedContext.current = contextKey;
    draftStore.current.activate({
      actorId: bootstrap.viewer.id,
      engagementId: engagement.id,
      roles: bootstrap.viewer.roles,
      permissions: engagement.permissions ?? [],
      scope: engagement.scope,
      companySourceBinding: engagement.company_source_binding,
      evidenceAcquisition: engagement.evidence_acquisition,
    });
    navigationMemory.current.activate(engagement, bootstrap.viewer);
    const collections: Record<string, Row[]> = {
      control: engagement.controls,
      task: engagement.tasks,
      person: engagement.people,
      request: engagement.requests,
      artifact: engagement.artifacts,
      population: engagement.populations,
      selection: engagement.selections,
      finding: engagement.findings,
      workpaper: engagement.workpapers,
      review: engagement.reviews,
      note: engagement.notes,
      meeting: engagement.meetings,
      calendar: engagement.calendar,
    };
    setDetail((previous) => {
      if (!previous) return null;
      if (previous.relatedContext && previous.relatedContext !== sourceContext)
        return null;
      if (
        previous.savedAtRevision !== undefined &&
        previous.savedAtRevision !== engagement.revision
      )
        return null;
      if (
        previous.returnToBoundSource &&
        !engagement.permissions?.includes("instruct")
      )
        return null;
      const rows = (collections[previous.kind] ?? []).filter(
        (row) => row.id === previous.row.id,
      );
      if (rows.length !== 1) return null;
      if (
        previous.pinnedReference &&
        !lineageReference(engagement, previous.pinnedReference)
      )
        return null;
      if (
        previous.relatedReference &&
        !resolveRelatedWork(engagement, previous.relatedReference)
      )
        return null;
      if (
        previous.focusVersion !== undefined &&
        !workpaperVersions(rows[0]).some(
          (version) => version.version === previous.focusVersion,
        )
      )
        return null;
      if (
        previous.focusMessage &&
        !resolveConsultationMessage(engagement, previous.focusMessage)
      )
        return null;
      return { ...previous, row: rows[0] };
    });
  }, [engagement, bootstrap, sourceContext]);
  useEffect(() => {
    if (
      !engagement ||
      detail?.kind !== "workpaper" ||
      !deferredPaper(detail.row, detail.focusVersion)
    )
      return;
    const e = engagement,
      d = detail,
      viewer = bootstrap?.viewer.id ?? "";
    const key = detailRequestKey(e, d, viewer);
    const version = Number(paperVersion(d.row, d.focusVersion)?.version);
    let cancelled = false;
    const current = () =>
      !cancelled &&
      detailRequestKey(
        detailCurrent.current.engagement,
        detailCurrent.current.detail,
        detailCurrent.current.viewer,
      ) === key;
    setDetailRead({ key, busy: true, error: "" });
    void loadWorkspaceDetail(e, "workpapers", d.row, version)
      .then((row) => {
        if (!current()) return;
        setDetail((previous) => (previous ? { ...previous, row } : null));
        setDetailRead({ key, busy: false, error: "" });
      })
      .catch((error) => {
        if (current())
          setDetailRead({ key, busy: false, error: (error as Error).message });
      });
    return () => {
      cancelled = true;
    };
  }, [
    engagement,
    bootstrap?.viewer.id,
    detail?.kind,
    detail?.row,
    detail?.focusVersion,
  ]);
  useEffect(() => {
    if (!engagement || !["GENERATING", "VALIDATING"].includes(engagement.phase))
      return;
    const epoch = navigationEpoch.current;
    let cancelled = false;
    const timer = setInterval(() => {
      void request<Engagement>(
        `/api/engagements/${encodeURIComponent(engagement.id)}`,
      )
        .then((e) => {
          if (!cancelled && epoch === navigationEpoch.current)
            setEngagement((old) =>
              old && old.id === e.id && old.revision <= e.revision
                ? normalize(e)
                : old,
            );
        })
        .catch((e) => {
          if (!cancelled && epoch === navigationEpoch.current)
            setError(e.message);
        });
    }, 1500);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [engagement?.id, engagement?.phase]);
  function navigate(next: Section) {
    if (!engagement) return;
    savePosition();
    restorePosition(next);
    setDetail(null);
    history.pushState(
      {},
      "",
      workspaceLink({ engagement: engagement.id, section: next }),
    );
  }
  async function open(id: string) {
    savePosition();
    history.pushState(
      {},
      "",
      workspaceLink({ engagement: id, section: "kickoff" }),
    );
    await load();
  }
  async function act(
    kind: string,
    payload: Record<string, unknown>,
    afterFormalSave?: () => Promise<boolean>,
  ) {
    if (!engagement) return;
    const epoch = navigationEpoch.current;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const e = normalize(
        await command(engagement.id, engagement.revision, kind, payload),
      );
      const cleanupFailed = afterFormalSave
        ? !(await afterFormalSave())
        : false;
      if (epoch !== navigationEpoch.current) return;
      setEngagement(e);
      setAction(null);
      setNotice(
        cleanupFailed
          ? "Formal record saved. Personal draft cleanup failed; the retained draft must be reviewed before reuse."
          : "Saved to this engagement.",
      );
      return e;
    } catch (e) {
      if (epoch !== navigationEpoch.current) return;
      setError(
        e instanceof ApiError && e.status === 409
          ? "This engagement changed in another session. Refresh to review the latest version before saving again."
          : (e as Error).message,
      );
      throw e;
    } finally {
      if (epoch === navigationEpoch.current) setBusy(false);
    }
  }
  function run(kind: string, payload: Record<string, unknown>) {
    void act(kind, payload).catch(() => {});
  }
  function edit(
    title: string,
    kind: string,
    fields: Field[],
    initial?: Record<string, unknown>,
    description?: string,
  ) {
    setEvidenceHandoff(null);
    setAction({
      title,
      kind,
      fields,
      initial,
      description,
      sourceBasis: engagement
        ? draftSourceBasis(
            engagement.company_source_binding,
            engagement.evidence_acquisition,
          )
        : undefined,
    });
  }
  async function create(payload: Record<string, unknown>) {
    const epoch = navigationEpoch.current;
    setBusy(true);
    setError("");
    try {
      let e = normalize(
        await request<Engagement>("/api/engagements", "POST", payload),
      );
      if (epoch !== navigationEpoch.current) return;
      currentEngagement.current = e.id;
      setEngagement(e);
      setSetup(false);
      history.pushState(
        {},
        "",
        `?engagement=${encodeURIComponent(e.id)}&view=kickoff`,
      );
      setSection("kickoff");
      e = normalize(await command(e.id, e.revision, "scenario.validate", {}));
      if (epoch !== navigationEpoch.current) return;
      currentEngagement.current = e.id;
      setEngagement(e);
      if (
        e.phase !== "INVALID" &&
        !((e.configuration as { selections?: Row[] })?.selections ?? []).some(
          (s) => s.authoring_mode === "CUSTOM",
        )
      ) {
        const built = normalize(
          await command(e.id, e.revision, "scenario.build", {}),
        );
        if (epoch === navigationEpoch.current) setEngagement(built);
      }
    } catch (e) {
      if (epoch !== navigationEpoch.current) return;
      setError((e as Error).message);
    } finally {
      if (epoch === navigationEpoch.current) setBusy(false);
    }
  }
  async function upload(file: File) {
    if (!engagement) return;
    const epoch = navigationEpoch.current;
    setBusy(true);
    setError("");
    try {
      const data = new FormData();
      data.set("file", file);
      data.set("kind", uploadKind);
      data.set("linked_id", uploadLink);
      data.set("expected_revision", String(engagement.revision));
      data.set("command_id", crypto.randomUUID());
      const uploaded = normalize(
        await request<Engagement>(
          `/api/engagements/${encodeURIComponent(engagement.id)}/uploads`,
          "POST",
          data,
        ),
      );
      if (epoch !== navigationEpoch.current) return;
      setEngagement(uploaded);
      setNotice("Original file retained with its submission history.");
    } catch (e) {
      if (epoch !== navigationEpoch.current) return;
      setError((e as Error).message);
    } finally {
      if (epoch === navigationEpoch.current) setBusy(false);
      if (epoch === navigationEpoch.current && uploadRef.current)
        uploadRef.current.value = "";
    }
  }
  if (unauthorized) return <Login onSuccess={() => void load()} />;
  if (!bootstrap)
    return (
      <main className="loading">
        <h1>Sable Harbor</h1>
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button onClick={() => void load()}>Retry connection</button>
          </>
        ) : (
          <p role="status">Opening your workroom…</p>
        )}
      </main>
    );
  const draftKind = action?.kind;
  const draftPaper =
    draftKind === "workpaper.update"
      ? engagement?.workpapers.find(
          (p) => p.id === action?.initial?.workpaper_id,
        )
      : undefined;
  const actionDraft =
    action &&
    engagement &&
    bootstrap &&
    (engagement.permissions ?? []).some(
      (p) => p === "learn" || p === "instruct",
    ) &&
    (draftKind === "note.create" ||
      draftKind === "workpaper.add" ||
      (draftKind === "workpaper.update" && draftPaper))
      ? {
          store: draftStore.current,
          remote: supports(bootstrap.capabilities, "personal_drafts"),
          key: {
            actorId: bootstrap.viewer.id,
            engagementId: engagement.id,
            kind: draftKind,
            objectId: draftPaper?.id ?? "new",
            baseVersion: draftPaper
              ? String(workpaperVersions(draftPaper).at(-1)?.version ?? "1")
              : "NEW",
          } as DraftKey,
          initial: compatibleWorkpaperValues(
            action.kind,
            draftPaper && !deferredPaper(draftPaper)
              ? newWorkpaperVersion(draftPaper)
              : (action.initial ?? {}),
            bootstrap.capabilities,
          ),
        }
      : undefined;
  const e = engagement;
  const renderEpoch = navigationEpoch.current;
  const selectedViewReference = getSelectedViewReference(detail);

  function restoreSavedView(
    location: SavedViewNavigation,
    row: Row | null,
    opener: HTMLButtonElement,
  ) {
    if (
      !e ||
      currentEngagement.current !== e.id ||
      renderEpoch !== navigationEpoch.current
    )
      return;
    if (location.reference && row) rememberContextPreviewOpener(opener);
    savePosition();
    setSection(location.section as Section);
    setQuery(location.query);
    setFramework(location.framework);
    setDetail(
      location.reference && row
        ? {
            kind: location.reference.kind,
            row,
            savedAtRevision: e.revision,
            ...(location.reference.kind === "workpaper" &&
            typeof location.reference.version === "number"
              ? { focusVersion: location.reference.version }
              : {}),
          }
        : null,
    );
    history.pushState(
      {},
      "",
      workspaceLink({
        engagement: e.id,
        section: location.section as Section,
      }),
    );
    requestAnimationFrame(() => {
      if (
        renderEpoch === navigationEpoch.current &&
        currentEngagement.current === e.id
      )
        window.scrollTo(0, location.scroll_top);
    });
  }

  const savedViewsPanel =
    e && !setup && bootstrap.capabilities.personal_views ? (
      <SavedViews
        engagement={e}
        viewerId={bootstrap.viewer.id}
        enabled={true}
        selectedReference={selectedViewReference}
        getNavigation={
          (() => {
            const targetSection = selectedViewReference
              ? savedReferenceSections[selectedViewReference.kind]
              : section;
            return {
              section: targetSection,
              query: targetSection === section ? query : "",
              framework: targetSection === section ? framework : "all",
              scroll_top: detail
                ? 0
                : Math.min(1000000, Math.max(0, Math.round(window.scrollY))),
            };
          }) as SavedViewsProps["getNavigation"]
        }
        onRestore={restoreSavedView}
      />
    ) : null;
  const checkpointPanel =
    e && !setup && bootstrap.capabilities.visit_checkpoints ? (
      <VisitCheckpoint
        engagement={e}
        viewerId={bootstrap.viewer.id}
        onPreview={(reference, row) => {
          rememberContextPreviewOpener();
          setDetail({
            kind: reference.kind,
            row,
            savedAtRevision: e.revision,
            ...(reference.kind === "workpaper" &&
            typeof reference.version === "number"
              ? { focusVersion: reference.version }
              : {}),
          });
        }}
      />
    ) : null;
  const handoffsPanel =
    e && !setup && bootstrap.capabilities.investigation_handoffs ? (
      <InvestigationHandoffs
        engagement={e}
        viewerId={bootstrap.viewer.id}
        enabled={true}
        selectedReference={selectedViewReference}
        onPreview={(kind, row, reference) => {
          rememberContextPreviewOpener();
          setDetail({
            kind,
            row,
            savedAtRevision: e.revision,
            ...(kind === "workpaper" && typeof reference?.version === "number"
              ? { focusVersion: reference.version }
              : {}),
          });
        }}
      />
    ) : null;

  const canTrain = bootstrap.viewer.roles.some((r) =>
    ["instructor", "trainer", "admin", "administrator"].includes(
      r.toLowerCase(),
    ),
  );
  const selectedSources =
    sourceSelection.key === sourceSelectionKey &&
    bootstrap.capabilities.company_message_sources
      ? sourceSelection.pins
      : [];
  const selectedConsultation =
    consultationSelection.key === sourceSelectionKey &&
    bootstrap.capabilities.company_consultations &&
    e &&
    activeMeeting &&
    consultationSelection.value &&
    validConsultation(e, activeMeeting.id, consultationSelection.value)
      ? consultationSelection.value
      : null;

  const updateEngagementSafe = (next: Engagement) => {
    if (!e || renderEpoch !== navigationEpoch.current || next.id !== e.id)
      return;
    setEngagement((current) =>
      current && current.id === next.id && current.revision <= next.revision
        ? normalize(next)
        : current,
    );
  };

  const handleSubmitMeetingMessage = async () => {
    if (!e || !activeMeeting) return;
    if (bootstrap.capabilities.background_jobs) {
      const pending = pendingSend.current;
      if (
        pending &&
        (pending.engagement !== e.id ||
          pending.sourceContext !== sourceContext ||
          pending.command.payload.meeting_id !== activeMeeting.id ||
          pending.command.payload.content !== message ||
          !sameConsultation(
            pending.command.payload.consultation,
            selectedConsultation,
          ) ||
          !samePins(
            pending.command.payload.source_records ?? [],
            selectedSources,
          ))
      ) {
        setError(
          "The previous send has an unconfirmed outcome. Inspect background work or restore the queued question before retrying.",
        );
        return;
      }
      const envelope = pending?.command ?? {
        command_id: crypto.randomUUID(),
        expected_revision: e.revision,
        kind: "meeting.message" as const,
        payload: {
          meeting_id: activeMeeting.id,
          content: message,
          ...(selectedConsultation
            ? { consultation: structuredClone(selectedConsultation) }
            : {}),
          ...(selectedSources.length
            ? { source_records: structuredClone(selectedSources) }
            : {}),
        },
      };
      pendingSend.current = {
        engagement: e.id,
        sourceContext,
        command: envelope,
      };
      setBusy(true);
      setError("");
      try {
        const job = await submitMeetingJob(e.id, envelope);
        if (renderEpoch !== navigationEpoch.current) return;
        pendingSend.current = null;
        setSubmittedMeetingJobs((prev) => ({
          ...prev,
          [job.id]: envelope.payload.meeting_id,
        }));
        setBgPollTrigger((n) => n + 1);
        setConsultationSelection((current) =>
          current.key === sourceSelectionKey &&
          sameConsultation(current.value, envelope.payload.consultation)
            ? { key: sourceSelectionKey, value: null }
            : current,
        );
        setMessage((current) =>
          current === envelope.payload.content ? "" : current,
        );
        setSourceSelection((current) =>
          current.key === sourceSelectionKey &&
          samePins(current.pins, envelope.payload.source_records ?? [])
            ? { key: sourceSelectionKey, pins: [] }
            : current,
        );
        setNotice(
          `Company reply ${job.status.toLowerCase()}. You can continue working; inspect background work for its status.`,
        );
      } catch (error) {
        if (renderEpoch === navigationEpoch.current)
          setError(
            `${(error as Error).message} The question is retained here; retry reuses the same request.`,
          );
      } finally {
        if (renderEpoch === navigationEpoch.current) setBusy(false);
      }
      return;
    }
    try {
      const saved = await act("meeting.message", {
        meeting_id: activeMeeting.id,
        content: message,
        ...(selectedConsultation
          ? { consultation: structuredClone(selectedConsultation) }
          : {}),
        ...(selectedSources.length
          ? { source_records: structuredClone(selectedSources) }
          : {}),
      });
      if (saved && renderEpoch === navigationEpoch.current) {
        setConsultationSelection((current) =>
          current.key === sourceSelectionKey &&
          sameConsultation(current.value, selectedConsultation)
            ? { key: sourceSelectionKey, value: null }
            : current,
        );
        setMessage((current) => (current === message ? "" : current));
        setSourceSelection((current) =>
          current.key === sourceSelectionKey &&
          samePins(current.pins, selectedSources)
            ? { key: sourceSelectionKey, pins: [] }
            : current,
        );
      }
    } catch {}
  };

  const handleRestorePending = () => {
    if (!e) return;
    const pending = pendingSend.current;
    if (!pending) return;
    if (pending.sourceContext !== sourceContext) {
      setError(
        "The source context changed. Inspect the original queued question; reselect sources before creating a new command.",
      );
      return;
    }
    if (
      (message && message !== pending.command.payload.content) ||
      (selectedConsultation &&
        !sameConsultation(
          selectedConsultation,
          pending.command.payload.consultation,
        )) ||
      (selectedSources.length &&
        !samePins(
          selectedSources,
          pending.command.payload.source_records ?? [],
        ))
    ) {
      setError(
        "Newer composer text or source selections are present. Keep them, or explicitly clear them before restoring the original queued question.",
      );
      return;
    }
    const target = e.meetings.find(
      (m) => m.id === pending.command.payload.meeting_id,
    );
    if (!target) return;
    if (
      pending.command.payload.consultation &&
      !validConsultation(e, target.id, pending.command.payload.consultation)
    ) {
      setError(
        "The original consultation references are no longer available. Inspect the retained queued input before creating a new request.",
      );
      return;
    }
    setConsultationSelection({
      key: meetingSourceKey(target),
      value: structuredClone(pending.command.payload.consultation ?? null),
    });
    setMeetingId(target.id);
    setMessage(pending.command.payload.content);
    setSourceSelection({
      key: meetingSourceKey(target),
      pins: structuredClone(pending.command.payload.source_records ?? []),
    });
  };

  const meetingView = e ? (
    <MeetingWorkspace
      engagement={e}
      bootstrap={bootstrap}
      section={section}
      activeMeeting={activeMeeting}
      message={message}
      busy={busy}
      bgJobs={bgJobs}
      submittedMeetingJobs={submittedMeetingJobs}
      selectedSources={selectedSources}
      selectedConsultation={selectedConsultation}
      sourceSelectionKey={sourceSelectionKey}
      sourceContext={sourceContext}
      pendingSend={pendingSend}
      onSelectMeeting={setMeetingId}
      onMessageChange={setMessage}
      onVoiceConfirm={(text, mode = "append") => {
        if (renderEpoch === navigationEpoch.current) {
          setMessage((prev) =>
            mode === "replace" || !prev.trim()
              ? text
              : `${prev.trimEnd()}\n\n${text}`,
          );
        }
      }}
      onSourcesChange={(pins) =>
        setSourceSelection({ key: sourceSelectionKey, pins })
      }
      onConsultationChange={(value) =>
        setConsultationSelection({ key: sourceSelectionKey, value })
      }
      onSubmitMessage={handleSubmitMeetingMessage}
      onRestorePending={handleRestorePending}
      onClearPending={() => {
        pendingSend.current = null;
        setNotice(
          "Local retry cleared. Any accepted background work still runs and remains in its history.",
        );
      }}
      onDetail={setDetail}
      onRun={run}
    />
  ) : null;

  const goHome = () => {
    ++navigationEpoch.current;
    clearContext();
    history.pushState({}, "", "/");
  };

  return (
    <TableWorkspace
      key={JSON.stringify([
        bootstrap.viewer.id,
        bootstrap.viewer.roles,
        e?.id,
        e?.permissions,
        e?.scope,
        e?.company_source_binding,
        e?.evidence_acquisition,
      ])}
    >
      <div className="app">
        <a href="#main" className="skip">
          Skip to workspace
        </a>
        <RailSidebar
          engagement={e}
          bootstrap={bootstrap}
          section={section}
          setup={setup}
          onHome={goHome}
          onNavigate={navigate}
          onLogout={() => {
            void request("/api/logout", "POST", {})
              .then(() => {
                ++navigationEpoch.current;
                clearContext();
                setBootstrap(null);
                setUnauthorized(true);
              })
              .catch((err) => setError(err.message));
          }}
        />
        <div className="main-shell">
          <TopHeader
            engagement={e}
            section={section}
            setup={setup}
            onNavigate={navigate}
          />
          <main id="main" tabIndex={-1}>
            {e && <WorkspaceOrientation engagement={e} bootstrap={bootstrap} />}
            {error && !action && (
              <div className="alert error" role="alert">
                <span>{error}</span>
                <button onClick={() => (e ? void open(e.id) : void load())}>
                  Refresh
                </button>
                <button aria-label="Dismiss error" onClick={() => setError("")}>
                  ✕
                </button>
              </div>
            )}
            {notice && (
              <div className="alert success" role="status">
                <span>{notice}</span>
                <button
                  aria-label="Dismiss notification"
                  onClick={() => setNotice("")}
                >
                  ✕
                </button>
              </div>
            )}
            {e && !setup && (
              <UtilityBar
                engagement={e}
                bootstrap={bootstrap}
                detail={detail}
                bgJobs={bgJobs}
                bgPollTrigger={bgPollTrigger}
                savedViewsPanel={savedViewsPanel}
                checkpointPanel={checkpointPanel}
                handoffsPanel={handoffsPanel}
                onDetail={setDetail}
                onOpenSearchHit={(
                  targetSection,
                  kind,
                  row,
                  id,
                  collection,
                ) => {
                  if (
                    currentEngagement.current !== e.id ||
                    renderEpoch !== navigationEpoch.current
                  )
                    return;
                  savePosition();
                  restorePosition(targetSection);
                  setDetail({ kind, row });
                  history.pushState(
                    {},
                    "",
                    workspaceLink({
                      engagement: e.id,
                      section: targetSection,
                      object: {
                        kind: collection as Parameters<
                          typeof workspaceLink
                        >[0]["object"] extends infer O
                          ? O extends { kind: infer K }
                            ? K
                            : never
                          : never,
                        id,
                      },
                    }),
                  );
                }}
                onBgJobsChange={setBgJobs}
                onInspectBackground={(kind) =>
                  navigate(
                    kind === "company.census.collect"
                      ? "populations"
                      : kind === "review.experimental"
                        ? "review"
                        : kind === "scenario.custom.author" ||
                            kind === "scenario.custom.edit"
                          ? "kickoff"
                          : "meetings",
                  )
                }
                onBackgroundCompleted={() => {
                  const epoch = navigationEpoch.current;
                  void request<Engagement>(
                    `/api/engagements/${encodeURIComponent(e.id)}`,
                  )
                    .then((next) => {
                      if (
                        epoch === navigationEpoch.current &&
                        currentEngagement.current === e.id
                      )
                        setEngagement((previous) =>
                          previous?.id === e.id &&
                          previous.revision <= next.revision
                            ? normalize(next)
                            : previous,
                        );
                    })
                    .catch((error) => {
                      if (epoch === navigationEpoch.current)
                        setError((error as Error).message);
                    });
                }}
              />
            )}
            {setup ? (
              <Setup
                bootstrap={bootstrap}
                busy={busy}
                onCreate={create}
                onCancel={() => setSetup(false)}
              />
            ) : !e ? (
              <div className="workspace">
                <div className="page-heading">
                  <div>
                    <h1>Engagement register</h1>
                    <p>Resume an engagement or establish a new scope.</p>
                  </div>
                  {canTrain && (
                    <button className="primary" onClick={() => setSetup(true)}>
                      New engagement +
                    </button>
                  )}
                </div>
                {bootstrap.engagements.length ? (
                  <Table
                    memoryKey="engagements"
                    rows={bootstrap.engagements}
                    onOpen={(r) => void open(r.id)}
                    columns={[
                      { key: "title", label: "Engagement" },
                      { key: "discipline", label: "Discipline" },
                      { key: "phase", label: "Stage" },
                      { key: "simulated_at", label: "Simulation date" },
                    ]}
                  />
                ) : (
                  <Empty title="No engagements assigned">
                    {canTrain
                      ? "Create an engagement to choose the discipline, scenario and scope."
                      : "Your trainer can assign an engagement to this account."}
                  </Empty>
                )}
              </div>
            ) : (
              <div className="workspace">
                <div className="page-heading">
                  <div>
                    <h1>{sections.find((s) => s[0] === section)?.[1]}</h1>
                    {section === "controls" && (
                      <p>
                        Track the work performed. Record conclusions separately.
                      </p>
                    )}
                    {section === "pbc" && (
                      <p>
                        Requests, original files and every round of support.
                      </p>
                    )}
                    {section === "review" && (
                      <p>
                        Assemble your work. Preserve the complete review trail.
                      </p>
                    )}
                  </div>
                  <Badge>{human(e.phase)}</Badge>
                </div>
                <CustomAuthoring
                  engagement={e}
                  busy={busy}
                  onCommand={run}
                  backgroundKinds={bootstrap.background_command_kinds ?? []}
                  onJobSubmitted={() => setBgPollTrigger((n) => n + 1)}
                />
                {e.permissions?.includes("instruct") &&
                  (e.trainer_encounter_counts?.length ?? 0) > 0 && (
                    <section aria-label="Trainer encounter allocation">
                      <h2>Planned encounters</h2>
                      {e.trainer_encounter_counts?.map((item) => (
                        <p key={item.option_id}>
                          {item.option_id}: approximately {item.planned}{" "}
                          affected initial requests from {item.eligible}{" "}
                          eligible {human(item.basis).toLowerCase()} encounters.{" "}
                          {item.excluded} excluded for unresolved participants.
                          Follow-ups remain part of the initial encounter.
                        </p>
                      ))}
                    </section>
                  )}
                {e.generation &&
                  [
                    "CONFIGURING",
                    "GENERATING",
                    "VALIDATING",
                    "INVALID",
                    "FAILED",
                  ].includes(e.phase) && (
                    <section className="generation">
                      <h2>
                        {e.generation.stage ?? "Preparing the engagement"}
                      </h2>
                      <p>{human(e.generation.state)}</p>
                      {e.generation.total !== undefined && (
                        <progress
                          max={e.generation.total}
                          value={e.generation.completed ?? 0}
                        />
                      )}
                      <ul>
                        {e.generation.errors?.map((err) => (
                          <li key={err}>{err}</li>
                        ))}
                      </ul>
                      <div className="actions">
                        <button
                          disabled={busy}
                          onClick={() => run("scenario.validate", {})}
                        >
                          Validate configuration
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => run("generation.retry", {})}
                        >
                          {e.scope_reconciliation_required
                            ? "Build revised scope"
                            : "Retry generation"}
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => run("generation.cancel", {})}
                        >
                          Cancel generation
                        </button>
                      </div>
                    </section>
                  )}
                {section === "kickoff" && (
                  <>
                    <div className="scope-strip">
                      <div>
                        <small>Programs</small>
                        <strong>{e.scope.programs?.join(" + ")}</strong>
                      </div>
                      <div>
                        <small>Report basis</small>
                        <strong>{e.scope.report_type}</strong>
                      </div>
                      <div>
                        <small>Period / assessment date</small>
                        <strong>
                          {e.scope.period_start} — {e.scope.period_end}
                        </strong>
                      </div>
                      <div>
                        <small>Boundaries</small>
                        <strong>{e.scope.boundaries?.join(", ")}</strong>
                      </div>
                      <button
                        onClick={() =>
                          edit(
                            "Propose scope revision",
                            "scope.update",
                            [
                              f("rationale", "Reason for revision", "textarea"),
                              f("period_start", "Period starts", "date"),
                              f("period_end", "Period ends", "date"),
                              f("timezone", "Engagement timezone (IANA)"),
                              f("fieldwork_start", "Fieldwork begins", "date"),
                              f("programs", "Programs, comma separated"),
                              f("boundaries", "Boundaries, comma separated"),
                            ],
                            {
                              ...e.scope,
                              programs: e.scope.programs.join(", "),
                              boundaries: e.scope.boundaries.join(", "),
                            },
                            "Earlier work remains bound to its original scope version.",
                          )
                        }
                      >
                        Revise scope
                      </button>
                    </div>
                    {meetingView}
                  </>
                )}
                {section === "controls" && (
                  <ControlsSection
                    engagement={e}
                    bootstrap={bootstrap}
                    busy={busy}
                    framework={framework}
                    gapTaskId={gapTaskId}
                    sourceContext={sourceContext}
                    gapOpener={gapOpener}
                    onFrameworkChange={setFramework}
                    onGapTaskId={setGapTaskId}
                    onCloseGap={closeGap}
                    onAct={act}
                    onEdit={edit}
                    onDetail={setDetail}
                    onEngagementUpdate={updateEngagementSafe}
                  />
                )}
                {bootstrap.capabilities.company_sources && (
                  <RetainedPanel
                    key={sourceContext + ":company-browser"}
                    active={section === "pbc"}
                  >
                    <CompanySources
                      key={e.id}
                      engagement={e}
                      busy={busy}
                      onCommand={act}
                    />
                  </RetainedPanel>
                )}
                <RetainedPanel active={section === "pbc"}>
                  <RequestReadBatch
                    engagement={e}
                    viewerId={bootstrap.viewer.id}
                    onState={updateEngagementSafe}
                  />
                </RetainedPanel>
                {section === "pbc" && (
                  <PbcSection
                    engagement={e}
                    bootstrap={bootstrap}
                    busy={busy}
                    uploadKind={uploadKind}
                    setUploadKind={setUploadKind}
                    uploadLink={uploadLink}
                    setUploadLink={setUploadLink}
                    uploadRef={uploadRef}
                    onUpload={upload}
                    onRun={run}
                    onEdit={edit}
                    onDetail={setDetail}
                    onEngagementUpdate={updateEngagementSafe}
                  />
                )}
                <RetainedPanel
                  key={sourceContext + ":original-comparison"}
                  active={section === "pbc"}
                >
                  <details>
                    <summary>Compare retained originals side by side</summary>
                    <OriginalComparison
                      engagement={e}
                      viewerId={bootstrap.viewer.id}
                    />
                  </details>
                </RetainedPanel>
                {section === "meetings" && (
                  <>
                    <div className="actions">
                      <button
                        className="primary"
                        onClick={() =>
                          edit(
                            "Request an owner meeting",
                            "meeting.create",
                            [
                              f("title", "Subject"),
                              linked("control_id", "Control", e.controls),
                              linked("person_id", "Participant", e.people),
                              select("mode", "Meeting mode", [
                                "immediate",
                                "scheduled",
                              ]),
                              f(
                                "scheduled_at",
                                "Scheduled date",
                                "date",
                                false,
                              ),
                              f(
                                "purpose",
                                "Topics and requested support",
                                "textarea",
                              ),
                            ],
                            { mode: "immediate" },
                          )
                        }
                      >
                        Request meeting +
                      </button>
                    </div>
                    {meetingView}
                  </>
                )}
                {section === "people" && (
                  <Table
                    memoryKey="people"
                    rows={e.people}
                    onOpen={(r, sequence) =>
                      setDetail({ row: r, kind: "person", sequence })
                    }
                    columns={[
                      { key: "name", label: "Person" },
                      { key: "title", label: "Role" },
                      { key: "department", label: "Team" },
                      { key: "location", label: "Location" },
                      { key: "control_ids", label: "Responsibilities" },
                      { key: "effective_from", label: "Effective from" },
                    ]}
                  />
                )}
                {bootstrap.capabilities.company_source_census && (
                  <div hidden={section !== "populations"}>
                    <SourceRecordCensus
                      engagement={e}
                      viewerId={bootstrap.viewer.id}
                      busy={busy}
                      backgroundKinds={bootstrap.background_command_kinds ?? []}
                      onCommand={act}
                      onJobSubmitted={() => setBgPollTrigger((n) => n + 1)}
                    />
                  </div>
                )}
                {section === "populations" && (
                  <PopulationsSection
                    engagement={e}
                    bootstrap={bootstrap}
                    busy={busy}
                    onRun={run}
                    onAct={act}
                    onEdit={edit}
                    onDetail={setDetail}
                    onEngagementUpdate={updateEngagementSafe}
                  />
                )}
                {section === "notes" && (
                  <NotesSection
                    engagement={e}
                    query={query}
                    onQueryChange={setQuery}
                    onEdit={edit}
                    onDetail={setDetail}
                  />
                )}
                {section === "calendar" &&
                  (() => {
                    const clockSim = formatSimulationTimestamp(
                      e.simulated_at,
                      e.scope?.timezone,
                      { dateStyle: "full", timeStyle: "short" },
                    );
                    return (
                      <>
                        <div className="clock-panel">
                          <div>
                            <p className="eyebrow">Simulated time</p>
                            <h2>{clockSim.formatted}</h2>
                            <p>Engagement timezone: {clockSim.timeZone}</p>
                            <p>
                              Advancement processes scheduled events. Real login
                              expiry is unaffected.
                            </p>
                          </div>
                          <div className="actions">
                            <button
                              onClick={() =>
                                run("clock.advance", { mode: "next_event" })
                              }
                              disabled={busy}
                            >
                              Next event
                            </button>
                            <button
                              onClick={() =>
                                run("clock.advance", { mode: "business_day" })
                              }
                              disabled={busy}
                            >
                              One business day
                            </button>
                            <button
                              onClick={() =>
                                edit(
                                  "Advance to a date",
                                  "clock.advance",
                                  [f("target", "Target date", "date")],
                                  { mode: "date" },
                                  "Every eligible intervening event is processed in order.",
                                )
                              }
                            >
                              Go to date
                            </button>
                          </div>
                        </div>
                        <Timeline
                          rows={e.calendar}
                          current={e.simulated_at}
                          timezone={clockSim.timeZone}
                        />
                        <h2>Recorded activity</h2>
                        <Table
                          memoryKey="events"
                          rows={e.events}
                          columns={[
                            { key: "id", label: "Event" },
                            { key: "kind", label: "Activity" },
                            { key: "simulated_at", label: "In-world date" },
                            { key: "recorded_at", label: "Recorded at" },
                            { key: "actor_id", label: "Actor" },
                            { key: "summary", label: "Record" },
                          ]}
                        />
                      </>
                    );
                  })()}
                {section === "findings" && (
                  <FindingsSection
                    engagement={e}
                    onEdit={edit}
                    onDetail={setDetail}
                  />
                )}
                <WorkpapersReviewSection
                  active={section === "review"}
                  engagement={e}
                  bootstrap={bootstrap}
                  busy={busy}
                  sourceContext={sourceContext}
                  reviewDesk={reviewDesk}
                  onReviewDeskChange={setReviewDesk}
                  referenceSelection={referenceSelection}
                  onReferenceSelectionChange={setReferenceSelection}
                  uploadKind={uploadKind}
                  setUploadKind={setUploadKind}
                  uploadLink={uploadLink}
                  setUploadLink={setUploadLink}
                  uploadRef={uploadRef}
                  onUpload={upload}
                  onRun={run}
                  onEdit={edit}
                  onDetail={setDetail}
                  onOpenEngagement={open}
                  onOpenExperimentalConsent={() => setExperimentalConsent(true)}
                />
                <footer className="workspace-footer">
                  <span>
                    {e.id} · revision {e.revision}
                  </span>
                  <span>
                    Training work product · No professional opinion issued
                  </span>
                </footer>
              </div>
            )}
          </main>
        </div>
        {action && (
          <ActionForm
            sourceContextStale={
              !!e &&
              action.sourceBasis !== undefined &&
              action.sourceBasis !==
                draftSourceBasis(
                  e.company_source_binding,
                  e.evidence_acquisition,
                )
            }
            onReviewSource={() => {
              if (!e) return;
              const basis = draftSourceBasis(
                e.company_source_binding,
                e.evidence_acquisition,
              );
              setAction((current) =>
                current
                  ? {
                      ...current,
                      sourceBasis: basis,
                    }
                  : null,
              );
            }}
            key={
              actionDraft
                ? JSON.stringify([actionDraft.key, actionDraft.remote])
                : action.kind + action.title
            }
            draft={actionDraft}
            submitError={error}
            support={
              e && ["workpaper.add", "workpaper.update"].includes(action.kind)
                ? (values, onChange, editable) => (
                    <>
                      {evidenceHandoff && (
                        <aside className="evidence-context">
                          <p>
                            Your existing personal draft is retained. Add the
                            selected original only after reviewing the restored
                            draft.
                          </p>
                          <p>Selected original: {evidenceHandoff.artifactId}</p>
                          <button
                            type="button"
                            disabled={
                              !editable ||
                              busy ||
                              evidenceHandoff.key !==
                                evidenceContextKey(
                                  e,
                                  bootstrap.viewer.id,
                                  evidenceHandoff.artifactId,
                                ) ||
                              !recordedEvidenceContext(
                                e,
                                evidenceHandoff.artifactId,
                              )?.canDraft
                            }
                            onClick={() => {
                              if (
                                editable &&
                                !busy &&
                                evidenceHandoff.key ===
                                  evidenceContextKey(
                                    e,
                                    bootstrap.viewer.id,
                                    evidenceHandoff.artifactId,
                                  ) &&
                                recordedEvidenceContext(
                                  e,
                                  evidenceHandoff.artifactId,
                                )?.canDraft
                              )
                                onChange({
                                  ...values,
                                  evidence_ids: appendEvidenceReference(
                                    values.evidence_ids,
                                    evidenceHandoff.artifactId,
                                  ).join(", "),
                                });
                            }}
                          >
                            Add this original to draft
                          </button>
                          {evidenceHandoff.key !==
                            evidenceContextKey(
                              e,
                              bootstrap.viewer.id,
                              evidenceHandoff.artifactId,
                            ) && (
                            <p role="status">
                              Source context changed. Reopen the current
                              original before linking it.
                            </p>
                          )}
                        </aside>
                      )}
                      <WorkpaperSupport
                        engagement={e}
                        viewerId={bootstrap.viewer.id}
                        values={values}
                        onTaskIds={
                          editable &&
                          supports(
                            bootstrap.capabilities,
                            "workpaper_procedure_links",
                          )
                            ? (ids) => onChange({ ...values, task_ids: ids })
                            : undefined
                        }
                        onAppendEvidence={
                          editable
                            ? (id) =>
                                onChange({
                                  ...values,
                                  evidence_ids: appendEvidenceReference(
                                    values.evidence_ids,
                                    id,
                                  ).join(", "),
                                })
                            : undefined
                        }
                      />
                    </>
                  )
                : undefined
            }
            onDraftCleanupFailure={() =>
              setNotice(
                "Formal record saved. Personal draft cleanup failed; the saved draft remains and must be reviewed before reuse.",
              )
            }
            action={action}
            busy={busy}
            onClose={() => {
              setAction(null);
              if (evidenceHandoff && e) {
                const artifact = e.artifacts.find(
                  (row) =>
                    row.id === evidenceHandoff.artifactId &&
                    row.status === "AVAILABLE",
                );
                if (
                  artifact &&
                  evidenceHandoff.key ===
                    evidenceContextKey(e, bootstrap.viewer.id, artifact.id)
                )
                  setDetail({ ...evidenceHandoff.detail, row: artifact });
                else
                  setNotice(
                    "Draft retained. The original source context changed; reopen it from current records.",
                  );
              }
              setEvidenceHandoff(null);
            }}
            onSubmit={async (payload, afterFormalSave) => {
              try {
                const saved = await act(
                  action.kind,
                  compatibleWorkpaperValues(
                    action.kind,
                    action.kind === "artifact.inspection.record"
                      ? inspectionSubmission(payload)
                      : payload,
                    bootstrap.capabilities,
                  ),
                  afterFormalSave,
                );
                if (
                  saved &&
                  actionDraft &&
                  renderEpoch === navigationEpoch.current
                )
                  actionDraft.store.discardObject(actionDraft.key);
                if (saved) setEvidenceHandoff(null);
                return Boolean(saved);
              } catch {
                return false;
              }
            }}
          />
        )}
        {detail && e && (
          <RecordDetailModal
            engagement={e}
            bootstrap={bootstrap}
            detail={detail}
            detailRead={detailRead}
            detailCurrent={detailCurrent}
            sourceContext={sourceContext}
            busy={busy}
            selectedViewReference={selectedViewReference}
            savedViewsPanel={savedViewsPanel}
            handoffsPanel={handoffsPanel}
            onDetail={setDetail}
            onClose={() => setDetail(null)}
            onEdit={edit}
            onRun={run}
            onNavigate={navigate}
            onError={setError}
            onBusyChange={setBusy}
            onEvidenceHandoff={setEvidenceHandoff}
          />
        )}
        {experimentalConsent && e && (
          <ReviewDialog
            engagement={e}
            bootstrap={bootstrap}
            busy={busy}
            backgroundKinds={bootstrap.background_command_kinds ?? []}
            onJobSubmitted={() => setBgPollTrigger((n) => n + 1)}
            onQueuedNotice={setNotice}
            onCommand={act}
            onClose={() => setExperimentalConsent(false)}
          />
        )}
      </div>
    </TableWorkspace>
  );
}
