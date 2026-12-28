import { human, str, type Engagement, type Row } from "./api";
import type { Field } from "./components";
import type { MessagePin } from "./companyConsultation";
import { selectedVersion } from "./investigationContext";
import type { RelatedWorkNavigation } from "./RelatedWork";
import type { RelatedWorkReference } from "./relatedWork";
import type { SavedViewReferenceDescriptor } from "./savedViews";
import { workspaceContext } from "./workspaceDetail";

export const sections = [
  ["kickoff", "Kickoff & scope"],
  ["controls", "Controls & tracker"],
  ["pbc", "PBC & evidence"],
  ["meetings", "Meetings · MRL"],
  ["people", "People"],
  ["populations", "Populations & samples"],
  ["notes", "Notes"],
  ["calendar", "Calendar & timeline"],
  ["findings", "Exceptions & remediation"],
  ["review", "Workpapers & review"],
] as const;

export type Section = (typeof sections)[number][0];

export const f = (
  name: string,
  label: string,
  type: Field["type"] = "text",
  required = true,
): Field => ({ name, label, type, required });

export const select = (
  name: string,
  label: string,
  values: string[],
): Field => ({
  ...f(name, label, "select"),
  options: values.map((value) => ({ value, label: human(value) })),
});

export const linked = (
  name: string,
  label: string,
  rows: Row[],
): Field => ({
  ...f(name, label, "select"),
  options: rows.map((r) => ({
    value: r.id,
    label: `${r.id} · ${str(r.title ?? r.name ?? r.subject ?? r.id)}`,
  })),
});

export function ownerText(e: Engagement | null, row: Row): string {
  const id = str(
    row.owner_id ??
      row.person_id ??
      (Array.isArray(row.owner_ids) ? row.owner_ids[0] : undefined),
  );
  const person = e?.people.find((p) => p.id === id);
  return person
    ? str(person.name)
    : str(row.owner ?? row.owner_id ?? row.person_id ?? row.owner_ids);
}

export function controlText(_e: Engagement | null, row: Row): string {
  return str(row.control_id);
}

export function workpaperFields(e: Engagement): Field[] {
  return [
    f("title", "Workpaper title"),
    linked("control_id", "Control", e.controls),
    select("section", "Section", [
      "scope",
      "risk_assessment",
      "planning",
      "walkthrough",
      "populations",
      "testing",
      "roll_forward",
      "findings",
      "conclusions",
      "report_draft",
      "review_notes",
    ]),
    f("objective", "Objective", "textarea"),
    f("procedures", "Nature, timing and extent", "textarea"),
    f("evidence_ids", "Evidence references"),
    f("conclusion", "Conclusion and limitations", "textarea"),
  ];
}

export type DetailContext = {
  row: Row;
  kind: string;
  sequence?: string[];
  returnTo?: DetailContext;
  focusVersion?: number;
  focusMessage?: MessagePin;
  savedAtRevision?: number;
  pinnedReference?: Row;
  relatedReference?: RelatedWorkReference;
  relatedContext?: string;
  relatedNavigation?: RelatedWorkNavigation;
  returnToBoundSource?: boolean;
};

export function detailRequestKey(
  e: Engagement | null,
  d: DetailContext | null,
  viewer = "",
) {
  return e && d
    ? JSON.stringify([
        workspaceContext(e, viewer),
        d.kind,
        d.row.id,
        d.focusVersion,
      ])
    : "";
}

export const savedReferenceSections: Record<string, Section> = {
  control: "controls",
  task: "controls",
  artifact: "pbc",
  population: "populations",
  selection: "populations",
  workpaper: "review",
};

export function getSelectedViewReference(
  detail: DetailContext | null,
): SavedViewReferenceDescriptor | null {
  if (!detail || !Object.hasOwn(savedReferenceSections, detail.kind)) {
    return null;
  }
  return {
    kind: detail.kind as SavedViewReferenceDescriptor["kind"],
    id: detail.row.id,
    version:
      detail.kind === "workpaper"
        ? (detail.focusVersion ?? selectedVersion("workpaper", detail.row))
        : typeof detail.row.version === "number"
          ? detail.row.version
          : null,
  };
}
