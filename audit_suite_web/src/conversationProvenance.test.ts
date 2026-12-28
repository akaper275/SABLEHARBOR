import { describe, it, expect } from "vitest";
import type { Row } from "./api";
import {
  resolveCitationTarget,
  retainedPinArtifacts,
} from "./conversationProvenance";
const pin = {
  system_id: "portfolio:SYS",
  record_id: "R",
  version: 2,
  sha256: "a".repeat(64),
};
const artifact = {
  id: "A",
  name: "Cash ledger export",
  status: "AVAILABLE",
  sha256: pin.sha256,
  source: {
    kind: "COLLECTED_COMPANY_SOURCE",
    receipt: {
      engagement_id: "E",
      source: {
        system: "SYS",
        source_system_alias: pin.system_id,
        record: "R",
        version: 2,
        sha256: pin.sha256,
      },
    },
  },
};
const e = {
  id: "E",
  artifacts: [artifact],
  controls: [{ id: "CC-1", title: "Access provisioning" }],
  tasks: [{ id: "T-01", title: "Inspect approvals" }],
  requests: [{ id: "PBC-01", title: "Q4 user listing" }],
  populations: [{ id: "POP-1", title: "New hires" }],
  workpapers: [{ id: "WP-1", title: "Walkthrough memo" }],
  notes: [{ id: "N-1", title: "Follow-up question" }],
  meetings: [{ id: "M-1", subject: "Controller interview" }],
};
describe("saved conversation source provenance", () => {
  it("links only an exact retained original using the collection alias", () =>
    expect(retainedPinArtifacts(e, pin).map((a) => a.id)).toEqual(["A"]));
  it("never redirects historical pins to newer versions or another route", () => {
    for (const delta of [
      { version: 3 },
      { system_id: "other:SYS" },
      { sha256: "b".repeat(64) },
      { record_id: "OTHER" },
    ])
      expect(retainedPinArtifacts(e, { ...pin, ...delta })).toEqual([]);
  });
  it("rejects other-engagement receipts and unavailable bytes", () => {
    expect(retainedPinArtifacts({ ...e, id: "OTHER" }, pin)).toEqual([]);
    expect(
      retainedPinArtifacts(
        { ...e, artifacts: [{ ...artifact, status: "UNAVAILABLE" } as Row] },
        pin,
      ),
    ).toEqual([]);
  });
  it("resolves workspace citations across retained collections and pin originals", () => {
    expect(resolveCitationTarget(e, "A", [])).toEqual({
      kind: "artifact",
      row: artifact,
      label: "Cash ledger export",
    });
    expect(resolveCitationTarget(e, "CC-1", [])).toMatchObject({
      kind: "control",
      label: "Access provisioning",
    });
    expect(resolveCitationTarget(e, "T-01", [])).toMatchObject({
      kind: "task",
      label: "Inspect approvals",
    });
    expect(resolveCitationTarget(e, "PBC-01", [])).toMatchObject({
      kind: "request",
      label: "Q4 user listing",
    });
    expect(resolveCitationTarget(e, "POP-1", [])).toMatchObject({
      kind: "population",
      label: "New hires",
    });
    expect(resolveCitationTarget(e, "WP-1", [])).toMatchObject({
      kind: "workpaper",
      label: "Walkthrough memo",
    });
    expect(resolveCitationTarget(e, "N-1", [])).toMatchObject({
      kind: "note",
      label: "Follow-up question",
    });
    expect(resolveCitationTarget(e, "M-1", [])).toMatchObject({
      kind: "meeting",
      label: "Controller interview",
    });
    expect(resolveCitationTarget(e, "R", [pin])).toEqual({
      kind: "artifact",
      row: artifact,
      label: "Cash ledger export",
    });
    expect(resolveCitationTarget(e, "EXTERNAL-ONLY", [pin])).toBeNull();
  });
});
