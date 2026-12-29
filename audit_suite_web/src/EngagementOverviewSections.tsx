import type { ReactNode } from "react";
import type { Engagement, Row } from "./api";
import { Table, type Field } from "./components";
import { Timeline } from "./Timeline";
import { formatSimulationTimestamp } from "./UtilityBar";
import { f } from "./workspaceHelpers";

type EditFn = (
  title: string,
  kind: string,
  fields: Field[],
  values?: Record<string, unknown>,
  note?: string,
) => void;

export function KickoffSection({
  engagement,
  meetingView,
  onEdit,
}: {
  engagement: Engagement;
  meetingView: ReactNode;
  onEdit: EditFn;
}) {
  return (
    <>
      <div className="scope-strip">
        <div>
          <small>Programs</small>
          <strong>{engagement.scope.programs?.join(" + ")}</strong>
        </div>
        <div>
          <small>Report basis</small>
          <strong>{engagement.scope.report_type}</strong>
        </div>
        <div>
          <small>Period / assessment date</small>
          <strong>
            {engagement.scope.period_start} — {engagement.scope.period_end}
          </strong>
        </div>
        <div>
          <small>Boundaries</small>
          <strong>{engagement.scope.boundaries?.join(", ")}</strong>
        </div>
        <button
          onClick={() =>
            onEdit(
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
                ...engagement.scope,
                programs: engagement.scope.programs.join(", "),
                boundaries: engagement.scope.boundaries.join(", "),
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
  );
}

export function PeopleSection({
  rows,
  onOpenPerson,
}: {
  rows: Row[];
  onOpenPerson: (row: Row, sequence: string[]) => void;
}) {
  return (
    <Table
      memoryKey="people"
      rows={rows}
      onOpen={onOpenPerson}
      columns={[
        { key: "name", label: "Person" },
        { key: "title", label: "Role" },
        { key: "department", label: "Team" },
        { key: "location", label: "Location" },
        { key: "control_ids", label: "Responsibilities" },
        { key: "effective_from", label: "Effective from" },
      ]}
    />
  );
}

export function CalendarSection({
  engagement,
  busy,
  onRun,
  onEdit,
}: {
  engagement: Engagement;
  busy: boolean;
  onRun: (kind: string, payload: Record<string, unknown>) => void;
  onEdit: EditFn;
}) {
  const clockSim = formatSimulationTimestamp(
    engagement.simulated_at,
    engagement.scope?.timezone,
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
            Advancement processes scheduled events. Real login expiry is
            unaffected.
          </p>
        </div>
        <div className="actions">
          <button
            onClick={() => onRun("clock.advance", { mode: "next_event" })}
            disabled={busy}
          >
            Next event
          </button>
          <button
            onClick={() => onRun("clock.advance", { mode: "business_day" })}
            disabled={busy}
          >
            One business day
          </button>
          <button
            onClick={() =>
              onEdit(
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
        rows={engagement.calendar}
        current={engagement.simulated_at}
        timezone={clockSim.timeZone}
      />
      <h2>Recorded activity</h2>
      <Table
        memoryKey="events"
        rows={engagement.events}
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
}
