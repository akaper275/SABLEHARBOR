import type { ReactNode } from "react";
import { str, type Bootstrap, type Engagement, type Row } from "./api";
import { BackgroundWork } from "./BackgroundWork";
import {
  summarizeBackgroundJobs,
  type BackgroundJob,
} from "./backgroundWork";
import { InvestigationContexts } from "./InvestigationContexts";
import { orientation } from "./navigation";
import { normalizeTimezone } from "./Timeline";
import WorkspaceSearch from "./WorkspaceSearch";
import { resolveSearchHit, searchKinds } from "./workspaceSearch";
import {
  sections,
  type DetailContext,
  type Section,
} from "./workspaceHelpers";

export function RailSidebar({
  engagement: e,
  bootstrap,
  section,
  setup,
  onHome,
  onNavigate,
  onLogout,
}: {
  engagement: Engagement | null;
  bootstrap: Bootstrap;
  section: Section;
  setup: boolean;
  onHome: () => void;
  onNavigate: (next: Section) => void;
  onLogout: () => void;
}) {
  const unreadCount =
    e?.requests.filter((r) => r.unread === true).length ?? 0;
  return (
    <aside className="rail" aria-label="Engagement sidebar">
      <a
        href="/"
        className="brand"
        aria-label="Sable Harbor home"
        onClick={(event) => {
          if (
            !event.metaKey &&
            !event.ctrlKey &&
            !event.shiftKey &&
            !event.altKey &&
            event.button === 0
          ) {
            event.preventDefault();
            onHome();
          }
        }}
      >
        <img
          src="/brand/sable-harbor__reverse-horizontal.svg"
          alt="Sable Harbor"
        />
      </a>
      <div className="rail-label">Audit training suite</div>
      <button className="engagement-switch" onClick={onHome}>
        <span>Engagements</span>
        <strong>{e?.title ?? "Your workroom"}</strong>
        <span>↗</span>
      </button>
      <nav aria-label="Engagement workspace">
        {sections.map(([id, label], i) => (
          <button
            key={id}
            disabled={!e || setup}
            className={e && section === id && !setup ? "active" : ""}
            aria-current={e && section === id && !setup ? "page" : undefined}
            onClick={() => onNavigate(id)}
          >
            <span>{String(i + 1).padStart(2, "0")}</span>
            {label}
            {id === "pbc" && unreadCount > 0 && (
              <b
                className="unread"
                aria-label={`${unreadCount} unread evidence ${unreadCount === 1 ? "update" : "updates"}`}
              >
                {unreadCount}
              </b>
            )}
          </button>
        ))}
      </nav>
      <footer>
        <span className="avatar">
          {bootstrap.viewer.display_name.slice(0, 1)}
        </span>
        <div>
          <strong>{bootstrap.viewer.display_name}</strong>
          <small>{bootstrap.viewer.roles.join(" · ")}</small>
        </div>
        <button aria-label="Sign out" onClick={onLogout}>
          ↪
        </button>
      </footer>
    </aside>
  );
}

export function formatSimulationTimestamp(
  raw: unknown,
  rawTimeZone: unknown,
  options: Intl.DateTimeFormatOptions,
): { formatted: string; timeZone: string } {
  const tz = normalizeTimezone(
    typeof rawTimeZone === "string" ? rawTimeZone : undefined,
  );
  const rawStr = str(raw);
  const date = new Date(rawStr);
  if (!raw || Number.isNaN(date.valueOf())) {
    return { formatted: rawStr, timeZone: tz };
  }
  try {
    return {
      formatted: new Intl.DateTimeFormat(undefined, {
        ...options,
        timeZone: tz,
      }).format(date),
      timeZone: tz,
    };
  } catch {
    return {
      formatted: new Intl.DateTimeFormat(undefined, {
        ...options,
        timeZone: "UTC",
      }).format(date),
      timeZone: "UTC",
    };
  }
}

export function TopHeader({
  engagement: e,
  section,
  setup,
  onNavigate,
}: {
  engagement: Engagement | null;
  section: Section;
  setup: boolean;
  onNavigate: (next: Section) => void;
}) {
  const sim = e
    ? formatSimulationTimestamp(e.simulated_at, e.scope?.timezone, {
        dateStyle: "medium",
      })
    : null;
  return (
    <header className="topbar">
      <div>
        <span className="status-dot" />
        Fictional training environment
      </div>
      {e && sim && (
        <div>
          Simulation date{" "}
          <strong>
            {sim.formatted} · {sim.timeZone}
          </strong>
          <button onClick={() => onNavigate("calendar")}>Calendar ↗</button>
        </div>
      )}
      <span>
        Workroom /{" "}
        {setup
          ? "New engagement"
          : e
            ? sections.find((s) => s[0] === section)?.[1]
            : "Engagements"}
      </span>
    </header>
  );
}

export function WorkspaceOrientation({
  engagement: e,
  bootstrap,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
}) {
  return (
    <div
      className="workspace-orientation"
      aria-label="Current engagement context"
    >
      <strong>{e.title}</strong>
      <span>
        Period: {e.scope.period_start} — {e.scope.period_end} ·{" "}
        {e.scope.report_type}
      </span>
      <span>
        {bootstrap.viewer.display_name} · {bootstrap.viewer.roles.join(" · ")}
      </span>
      <details className="orientation-details">
        <summary>Scope &amp; permissions</summary>
        <div>
          {Boolean(e.company_source_binding) && (
            <span>
              Company: {str((e.company_source_binding as Row).company)} · Branch:{" "}
              {str((e.company_source_binding as Row).branch)}
            </span>
          )}{" "}
          <span>
            Boundary: {orientation(e, bootstrap.viewer).boundaries.join(" · ")}
          </span>{" "}
          <span>
            Engagement permissions:{" "}
            {(e.permissions ?? []).join(" · ") || "None reported"}
          </span>
        </div>
      </details>
    </div>
  );
}

export function UtilityBar({
  engagement: e,
  bootstrap,
  detail,
  bgJobs,
  bgPollTrigger,
  savedViewsPanel,
  checkpointPanel,
  handoffsPanel,
  onDetail,
  onOpenSearchHit,
  onBgJobsChange,
  onInspectBackground,
  onBackgroundCompleted,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  detail: DetailContext | null;
  bgJobs: BackgroundJob[];
  bgPollTrigger: number;
  savedViewsPanel: ReactNode;
  checkpointPanel: ReactNode;
  handoffsPanel: ReactNode;
  onDetail: (next: DetailContext) => void;
  onOpenSearchHit: (section: Section, kind: string, row: Row, id: string, collection: string) => void;
  onBgJobsChange: (jobs: BackgroundJob[]) => void;
  onInspectBackground: (kind?: string) => void;
  onBackgroundCompleted: () => void;
}) {
  const { running: runningCount, failed: failedCount } =
    summarizeBackgroundJobs(bgJobs);

  return (
    <div className="utility-bar" aria-label="Workspace utilities">
      <WorkspaceSearch
        engagement={e}
        viewerId={bootstrap.viewer.id}
        onPreview={(kind, row) => onDetail({ kind, row })}
        onOpenRecord={(hit) => {
          const row = resolveSearchHit(e, hit);
          if (!row) return;
          onOpenSearchHit(
            hit.section,
            hit.kind,
            row,
            hit.id,
            searchKinds[hit.kind].collection,
          );
        }}
      />
      <div data-retained-contexts hidden={!!detail} inert={!!detail}>
        {savedViewsPanel}
        {checkpointPanel}
        {handoffsPanel}
      </div>
      {bootstrap.capabilities.workspace_contexts && (
        <InvestigationContexts
          engagement={e}
          viewerId={bootstrap.viewer.id}
          onPreview={(kind, row) => onDetail({ kind, row })}
        />
      )}
      {bootstrap.capabilities.background_jobs && (
        <details className="panel background-work-panel">
          <summary>
            <span>Company replies and background work</span>
            {(runningCount > 0 || failedCount > 0) && (
              <span className="badge bg-status-summary" aria-live="polite">
                {[
                  runningCount > 0 ? `${runningCount} running` : "",
                  failedCount > 0 ? `${failedCount} failed` : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            )}
          </summary>
          <BackgroundWork
            engagement={e}
            viewerId={bootstrap.viewer.id}
            pollTrigger={bgPollTrigger}
            onJobsChange={onBgJobsChange}
            onInspect={onInspectBackground}
            onCompleted={onBackgroundCompleted}
          />
        </details>
      )}
    </div>
  );
}
