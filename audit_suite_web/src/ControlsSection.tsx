import type { MutableRefObject } from "react";
import {
  normalize,
  requestHasDelivery,
  str,
  human,
  type Bootstrap,
  type Engagement,
  type Row,
} from "./api";
import { Badge, Table, type Field } from "./components";
import { TaskGapPanel } from "./TaskGapPanel";
import { canRecordTaskGap, taskEligibleForGap } from "./taskGap";
import TemporalCoverage from "./TemporalCoverage";
import { WorkGuidance } from "./WorkGuidance";
import { WorkStatus } from "./WorkStatus";
import {
  f,
  linked,
  ownerText,
  select,
  type DetailContext,
} from "./workspaceHelpers";

export function ControlsSection({
  engagement: e,
  bootstrap,
  busy,
  framework,
  gapTaskId,
  sourceContext,
  gapOpener,
  onFrameworkChange,
  onGapTaskId,
  onCloseGap,
  onAct,
  onEdit,
  onDetail,
  onEngagementUpdate,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  busy: boolean;
  framework: string;
  gapTaskId: string | null;
  sourceContext: string;
  gapOpener: MutableRefObject<{
    element: HTMLButtonElement;
    context: string;
  } | null>;
  onFrameworkChange: (value: string) => void;
  onGapTaskId: (taskId: string) => void;
  onCloseGap: () => void;
  onAct: (
    kind: string,
    payload: Record<string, unknown>,
  ) => Promise<Engagement | undefined>;
  onEdit: (
    title: string,
    kind: string,
    fields: Field[],
    initial?: Record<string, unknown>,
    description?: string,
  ) => void;
  onDetail: (next: DetailContext) => void;
  onEngagementUpdate: (next: Engagement) => void;
}) {
  const controlLink = (row: Row) => {
    const id = str(row.control_id);
    const control = e.controls.find((c) => c.id === id);
    return control ? (
      <button
        className="text-link"
        onClick={() => onDetail({ row: control, kind: "control" })}
      >
        {id}
      </button>
    ) : (
      id
    );
  };

  const ownerLink = (row: Row) => {
    const id = str(
      row.owner_id ??
        row.person_id ??
        (Array.isArray(row.owner_ids) ? row.owner_ids[0] : undefined),
    );
    const person = e.people.find((p) => p.id === id);
    return person ? (
      <button
        className="text-link"
        onClick={() => onDetail({ row: person, kind: "person" })}
      >
        {str(person.name)}
      </button>
    ) : (
      str(row.owner ?? row.owner_id ?? row.person_id ?? row.owner_ids)
    );
  };

  return (
    <>
      {bootstrap.capabilities.work_status && (
        <WorkStatus
          key={e.id}
          engagement={e}
          onPreview={(kind, row, reference) =>
            onDetail({
              kind,
              row,
              ...(kind === "workpaper" &&
              typeof reference?.version === "number"
                ? { focusVersion: reference.version }
                : {}),
              savedAtRevision: e.revision,
            })
          }
        />
      )}
      {bootstrap.capabilities.work_guidance && (
        <WorkGuidance
          engagement={e}
          viewerId={bootstrap.viewer.id}
          busy={busy}
          onCommand={onAct}
          onPreview={(kind, row, pin) =>
            onDetail({
              kind,
              row,
              ...(kind === "workpaper" && typeof pin.version === "number"
                ? { focusVersion: pin.version }
                : {}),
              savedAtRevision: e.revision,
            })
          }
        />
      )}
      <TemporalCoverage engagement={e} busy={busy} onCommand={onAct} />
      <div className="actions">
        <label>
          Program view
          <select
            value={framework}
            onChange={(event) => onFrameworkChange(event.target.value)}
          >
            <option value="all">All shared work</option>
            {e.scope.programs.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <button
          onClick={() =>
            onEdit("Add procedure", "task.create", [
              f("title", "Procedure / objective"),
              linked("control_id", "Control", e.controls),
              select("test_type", "Test type", [
                "TOD",
                "IMPLEMENTATION",
                "TOE",
                "SUBSTANTIVE",
                "INTERIM",
                "ROLL_FORWARD",
                "OTHER",
              ]),
              f("rationale", "Purpose and methodology", "textarea"),
            ])
          }
        >
          Add procedure
        </button>
      </div>
      <div className="progress-strip">
        <span>
          <b>
            {
              e.tasks.filter(
                (t) => String(t.status).toUpperCase() === "COMPLETE",
              ).length
            }
          </b>{" "}
          /{" "}
          {
            e.tasks.filter(
              (t) => String(t.status).toUpperCase() !== "NOT_APPLICABLE",
            ).length
          }{" "}
          tasks reported complete
        </span>
        <span>
          <b>{e.requests.filter(requestHasDelivery).length}</b> /{" "}
          {e.requests.length} requests received
        </span>
        <span>Progress is not assurance.</span>
      </div>
      <Table
        memoryKey="procedures"
        rows={e.tasks.filter(
          (t) =>
            framework === "all" ||
            (Array.isArray(t.frameworks) ? t.frameworks : []).includes(
              framework,
            ),
        )}
        columns={[
          {
            key: "inspect",
            label: "Inspect",
            sortable: false,
            render: (r, sequence) => (
              <button
                type="button"
                onClick={() => onDetail({ row: r, kind: "task", sequence })}
              >
                Inspect procedure {r.id}
              </button>
            ),
          },
          {
            key: "id",
            label: "Task",
            render: (r) => (
              <button
                className="text-link"
                onClick={() =>
                  onEdit(
                    "Update task",
                    "task.update",
                    [
                      select("status", "Reported status", [
                        "NOT_STARTED",
                        "IN_PROGRESS",
                        "COMPLETE",
                        "NOT_APPLICABLE",
                      ]),
                      select("conclusion", "Test conclusion", [
                        "NOT_RUN",
                        "PASS",
                        "FAIL",
                        "LIMITATION",
                        "NOT_APPLICABLE",
                      ]),
                      f("rationale", "Rationale / notes", "textarea"),
                    ],
                    {
                      task_id: r.id,
                      status: r.status,
                      conclusion: r.conclusion,
                      rationale: r.rationale,
                    },
                  )
                }
              >
                {r.id}
              </button>
            ),
          },
          { key: "title", label: "Procedure" },
          {
            key: "control_id",
            label: "Control",
            render: controlLink,
          },
          {
            key: "owner_id",
            label: "Owner",
            render: ownerLink,
            searchValue: (r) => ownerText(e, r),
          },
          {
            key: "test_type",
            label: "Work type",
            render: (r) => str(r.test_type ?? r.kind),
            searchValue: (r) => str(r.test_type ?? r.kind),
          },
          {
            key: "status",
            label: "Reported status",
            render: (r) => <Badge>{human(r.status)}</Badge>,
          },
          { key: "conclusion", label: "Conclusion" },
          {
            key: "note",
            label: "Notes",
            render: (r) => str(r.note ?? r.rationale ?? r.notes),
            searchValue: (r) => str(r.note ?? r.rationale ?? r.notes),
          },
          {
            key: "gap",
            label: "Gap record",
            sortable: false,
            render: (r) => (
              <button
                type="button"
                onClick={(event) => {
                  gapOpener.current = {
                    element: event.currentTarget,
                    context: sourceContext,
                  };
                  onGapTaskId(r.id);
                }}
              >
                {canRecordTaskGap(e) && taskEligibleForGap(r)
                  ? "Record gap"
                  : "View gaps"}
              </button>
            ),
          },
        ]}
      />
      {gapTaskId && (
        <TaskGapPanel
          key={sourceContext + ":" + gapTaskId}
          engagement={e}
          taskId={gapTaskId}
          viewerId={bootstrap.viewer.id}
          onClose={onCloseGap}
          onState={(next) => {
            onEngagementUpdate(normalize(next));
          }}
        />
      )}
      <h2>Common control register</h2>
      <Table
        memoryKey="controls"
        rows={e.controls}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "control", sequence })
        }
        columns={[
          { key: "id", label: "Control" },
          { key: "title", label: "Control description" },
          {
            key: "owner_ids",
            label: "Owners",
            render: ownerLink,
            searchValue: (r) => ownerText(e, r),
          },
          { key: "frameworks", label: "Programs" },
        ]}
      />
    </>
  );
}
