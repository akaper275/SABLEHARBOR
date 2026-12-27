import { artifactURL, str, type Bootstrap, type Engagement, type Row } from "./api";
import CompanyPopulation from "./CompanyPopulation";
import { Table, type Field } from "./components";
import ParentSupport from "./ParentSupport";
import { SampleExecutions } from "./SampleExecutions";
import SampleResponses from "./SampleResponses";
import SelectionImport from "./SelectionImport";
import { f, linked, select, type DetailContext } from "./workspaceHelpers";

export function PopulationsSection({
  engagement: e,
  bootstrap,
  busy,
  onRun,
  onAct,
  onEdit,
  onDetail,
  onEngagementUpdate,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  busy: boolean;
  onRun: (kind: string, payload: Record<string, unknown>) => void;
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
        bootstrap.capabilities.company_populations !== false && (
          <CompanyPopulation
            key={e.id + ":population"}
            engagement={e}
            busy={busy}
            onCommand={onAct}
          />
        )}
      <ParentSupport engagement={e} busy={busy} onCommand={onRun} />
      <div className="actions">
        <button
          onClick={() =>
            onEdit("Select population items", "population.select", [
              linked("population_id", "Source population", e.populations),
              select("method", "Selection method", [
                "manual",
                "simple_random",
                "systematic",
                "stratified",
                "entire_population",
                "nested",
              ]),
              f("selected_ids", "Selected IDs, one per line", "textarea", false),
              f("size", "Requested sample size", "number", false),
              f("seed", "Selection seed", "text", false),
              f("purpose", "Purpose and methodology rationale", "textarea"),
              f("parent_selection_id", "Parent selection ID", "text", false),
            ])
          }
        >
          Make selection
        </button>
        <button
          onClick={() =>
            onEdit("Request support for selected items", "pbc.create", [
              linked("selection_id", "Selection", e.selections),
              linked("person_id", "Evidence owner", e.people),
              f("title", "Requested support"),
              f("purpose", "Purpose", "textarea"),
              f("due_at", "Due date", "date"),
            ])
          }
        >
          Request selected-item support
        </button>
        <button
          onClick={() =>
            onEdit(
              "Sampling calculation",
              "population.calculate",
              [
                select("method", "Calculation method", [
                  "zero_deviation_attribute",
                  "manual_methodology",
                ]),
                f("population_size", "Population size", "number"),
                f("confidence", "Confidence (0–1)", "number"),
                f("tolerable_rate", "Tolerable deviation (0–1)", "number"),
                f("rationale", "Methodology and assumptions", "textarea"),
              ],
              undefined,
              "This is a mathematical training helper. Sample size does not establish professional sufficiency.",
            )
          }
        >
          Sampling calculator
        </button>
      </div>
      <div className="actions">
        <button
          disabled={busy}
          onClick={() =>
            onEdit("Assess population reliability", "population.assess", [
              linked("population_id", "Population version", e.populations),
              select("status", "Reliability decision", [
                "RECEIVED",
                "PROVISIONAL",
                "UNDER_RELIABILITY_EVALUATION",
                "READY_FOR_PURPOSE",
                "DISPUTED",
              ]),
              f("purpose", "Intended use"),
              f("rationale", "Evidence and rationale", "textarea"),
              f(
                "observable_artifact_ids",
                "Available source artifact IDs",
                "textarea",
              ),
            ])
          }
        >
          Assess reliability
        </button>
        <button
          disabled={busy}
          onClick={() =>
            onEdit("Export population", "population.export", [
              linked("population_id", "Population version", e.populations),
            ])
          }
        >
          Export population
        </button>
        <button
          disabled={busy}
          onClick={() =>
            onEdit("Export selected IDs", "selection.export", [
              linked("selection_id", "Selection", e.selections),
            ])
          }
        >
          Export selected IDs
        </button>
      </div>
      <Table
        memoryKey="populations"
        rows={e.populations}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "population", sequence })
        }
        columns={[
          { key: "id", label: "Population" },
          { key: "title", label: "Purpose / unit" },
          { key: "count", label: "Supplied records" },
          { key: "version", label: "Version" },
          { key: "parent_selection_id", label: "Parent selection" },
          { key: "status", label: "Reliability disposition" },
          {
            key: "artifact_id",
            label: "Original",
            sortable: false,
            render: download,
          },
        ]}
      />
      <SelectionImport engagement={e} onSaved={onEngagementUpdate} />
      <SampleResponses engagement={e} busy={busy} onCommand={onRun} />
      <SampleExecutions
        key={bootstrap.viewer.id}
        engagement={e}
        supported={bootstrap.capabilities.sample_executions === true}
        busy={busy}
        onCommand={onAct}
      />
      <h2>Selection history</h2>
      <Table
        memoryKey="selections"
        rows={e.selections}
        onOpen={(r, sequence) =>
          onDetail({ row: r, kind: "selection", sequence })
        }
        columns={[
          { key: "id", label: "Selection" },
          { key: "population_id", label: "Population" },
          { key: "method", label: "Method" },
          { key: "selected_ids", label: "Selected IDs" },
          { key: "purpose", label: "Purpose" },
          { key: "parent_selection_id", label: "Parent" },
        ]}
      />
      <p className="notice">
        A supplied population may be incomplete. Reliability work, targeted
        selections and statistical sampling remain distinct. Later selections
        preserve their predecessors.
      </p>
    </>
  );
}
