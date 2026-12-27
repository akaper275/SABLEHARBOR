import { str, type Engagement, type Row } from "./api";
import { Table, type Field } from "./components";
import { f, linked, select, type DetailContext } from "./workspaceHelpers";

export function FindingsSection({
  engagement: e,
  onEdit,
  onDetail,
}: {
  engagement: Engagement;
  onEdit: (
    title: string,
    kind: string,
    fields: Field[],
    initial?: Record<string, unknown>,
    description?: string,
  ) => void;
  onDetail: (next: DetailContext) => void;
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

  return (
    <>
      <div className="actions">
        <button
          className="primary"
          onClick={() =>
            onEdit("Record observation or finding", "finding.create", [
              f("title", "Condition observed"),
              linked("control_id", "Control", e.controls),
              select("classification", "Record type", [
                "observation",
                "exception",
                "finding",
                "evidence_limitation",
              ]),
              f("criterion", "Criterion / objective", "textarea"),
              f("evidence_ids", "Supporting evidence IDs"),
              f("condition", "Facts, limitations and effect", "textarea"),
            ])
          }
        >
          Record issue +
        </button>
      </div>
      <Table
        memoryKey="findings"
        rows={e.findings}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "finding", sequence })
        }
        columns={[
          { key: "id", label: "Issue" },
          { key: "title", label: "Condition" },
          { key: "control_id", label: "Control", render: controlLink },
          { key: "classification", label: "Type" },
          { key: "status", label: "Disposition" },
          { key: "due_at", label: "Remediation due" },
          { key: "original_result", label: "Original result" },
        ]}
      />
      <p className="notice">
        A later correction or passing retest preserves the original condition
        and period. Missing evidence does not itself prove fraud or a design
        failure.
      </p>
    </>
  );
}
