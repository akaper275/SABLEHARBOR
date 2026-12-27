import type { RefObject } from "react";
import {
  artifactURL,
  human,
  normalize,
  str,
  type Bootstrap,
  type Engagement,
  type Row,
} from "./api";
import { Badge, Table, type Field } from "./components";
import { requestBoundaryFields } from "./requestBoundary";
import SourceImpact from "./SourceImpact";
import { UploadControls } from "./UploadControls";
import { f, linked, ownerText, type DetailContext } from "./workspaceHelpers";

export function PbcSection({
  engagement: e,
  bootstrap,
  busy,
  uploadKind,
  setUploadKind,
  uploadLink,
  setUploadLink,
  uploadRef,
  onUpload,
  onRun,
  onEdit,
  onDetail,
  onEngagementUpdate,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  busy: boolean;
  uploadKind: string;
  setUploadKind: (value: string) => void;
  uploadLink: string;
  setUploadLink: (value: string) => void;
  uploadRef: RefObject<HTMLInputElement | null>;
  onUpload: (file: File) => Promise<void>;
  onRun: (kind: string, payload: Record<string, unknown>) => void;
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

  const download = (row: Row) => (
    <a
      className="text-link"
      href={artifactURL(e.id, str(row.artifact_id ?? row.id))}
    >
      Download original
    </a>
  );

  return (
    <>
      {bootstrap.capabilities.company_sources &&
        bootstrap.capabilities.company_source_impact !== false && (
          <SourceImpact
            key={e.id + ":impact"}
            engagement={e}
            viewerId={bootstrap.viewer.id}
            dispositionsEnabled={
              bootstrap.capabilities.source_impact_dispositions === true
            }
            onState={(next) => onEngagementUpdate(normalize(next))}
            onPreview={(kind, row, reference) =>
              onDetail({
                kind,
                row,
                ...(kind === "workpaper" &&
                typeof reference?.version === "number"
                  ? { focusVersion: reference.version }
                  : {}),
              })
            }
          />
        )}
      <div className="actions">
        <button
          className="primary"
          onClick={() =>
            onEdit("Issue evidence request", "pbc.create", [
              f("title", "Requested item"),
              ...requestBoundaryFields(e.scope.boundaries),
              linked("control_id", "Control", e.controls),
              linked("person_id", "Evidence owner", e.people),
              f("purpose", "Purpose and expected support", "textarea"),
              f("due_at", "Due date", "date"),
              f("period_start", "Coverage starts", "date"),
              f("period_end", "Coverage ends", "date"),
            ])
          }
        >
          New PBC request +
        </button>
        <button onClick={() => onRun("review.export", { edition: "evidence" })}>
          Export evidence manifest & files
        </button>
      </div>
      <Table
        memoryKey="requests"
        rows={e.requests}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "request", sequence })
        }
        columns={[
          { key: "id", label: "PBC" },
          { key: "title", label: "Request" },
          { key: "control_id", label: "Control", render: controlLink },
          {
            key: "owner_id",
            label: "Owner",
            render: ownerLink,
            searchValue: (r) => ownerText(e, r),
          },
          { key: "due_at", label: "Due" },
          {
            key: "status",
            label: "Request status",
            render: (r) => <Badge>{human(r.status)}</Badge>,
          },
          { key: "round", label: "Round" },
        ]}
      />
      <h2>Original evidence files</h2>
      <Table
        memoryKey="artifacts"
        rows={e.artifacts.filter((a) => a.kind !== "workpaper")}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "artifact", sequence })
        }
        columns={[
          { key: "name", label: "Original file" },
          { key: "request_id", label: "PBC" },
          { key: "version", label: "Version" },
          { key: "covered_period", label: "Effective coverage" },
          { key: "received_at", label: "Received" },
          { key: "id", label: "File", sortable: false, render: download },
        ]}
      />
      <UploadControls
        kind={uploadKind}
        setKind={setUploadKind}
        link={uploadLink}
        setLink={setUploadLink}
        requests={e.requests}
        inputRef={uploadRef}
        busy={busy}
        onFile={onUpload}
      />
    </>
  );
}
