import type { Engagement, Row } from "./api";
import type { SourcePin } from "./meetingSources";
/** Match retained originals by explicit physical identity/version/hash, never narrative. */
export function retainedPinArtifacts(
  e: Pick<Engagement, "id" | "artifacts">,
  pin: SourcePin,
): Row[] {
  return e.artifacts.filter((a) => {
    const source = a.source as
      | {
          kind?: string;
          receipt?: {
            engagement_id?: string;
            source?: Record<string, unknown>;
          };
        }
      | undefined;
    const receipt = source?.receipt,
      physical = receipt?.source;
    return (
      source?.kind === "COLLECTED_COMPANY_SOURCE" &&
      receipt?.engagement_id === e.id &&
      a.status === "AVAILABLE" &&
      a.sha256 === pin.sha256 &&
      physical?.sha256 === pin.sha256 &&
      physical?.record === pin.record_id &&
      physical?.version === pin.version &&
      (physical?.source_system_alias ?? physical?.system) === pin.system_id
    );
  });
}

export type CitationTarget = {
  kind: string;
  row: Row;
  label: string;
};

function rowLabel(row: Row, fallback: string): string {
  for (const field of ["title", "name", "subject", "label"] as const) {
    const val = row[field];
    if (typeof val === "string" && val.trim()) return val.trim();
  }
  return fallback;
}

export function resolveCitationTarget(
  e: Pick<
    Engagement,
    | "id"
    | "artifacts"
    | "controls"
    | "tasks"
    | "requests"
    | "populations"
    | "workpapers"
    | "notes"
    | "meetings"
  >,
  id: string,
  pins: SourcePin[] = [],
): CitationTarget | null {
  const collections: readonly {
    kind: string;
    rows: Row[] | undefined;
    fallback: string;
  }[] = [
    { kind: "artifact", rows: e.artifacts, fallback: "Artifact" },
    { kind: "control", rows: e.controls, fallback: "Control" },
    { kind: "task", rows: e.tasks, fallback: "Procedure" },
    { kind: "request", rows: e.requests, fallback: "Request" },
    { kind: "population", rows: e.populations, fallback: "Population" },
    { kind: "workpaper", rows: e.workpapers, fallback: "Workpaper" },
    { kind: "note", rows: e.notes, fallback: "Note" },
    { kind: "meeting", rows: e.meetings, fallback: "Meeting" },
  ];
  for (const { kind, rows, fallback } of collections) {
    const match = rows?.find((r) => r.id === id);
    if (match) {
      return { kind, row: match, label: rowLabel(match, fallback) };
    }
  }
  for (const pin of pins) {
    const matchesPin =
      pin.record_id === id ||
      `${pin.system_id}/${pin.record_id}` === id ||
      `${pin.system_id}:${pin.record_id}` === id ||
      pin.sha256 === id;
    if (!matchesPin) continue;
    const retained = retainedPinArtifacts(e, pin)[0];
    if (retained) {
      return {
        kind: "artifact",
        row: retained,
        label: rowLabel(retained, "Retained original"),
      };
    }
  }
  return null;
}
