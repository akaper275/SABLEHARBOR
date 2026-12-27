import type { MutableRefObject, ReactNode } from "react";
import {
  artifactURL,
  canReviewWorkpaper,
  human,
  newWorkpaperVersion,
  str,
  workpaperVersions,
  type Bootstrap,
  type Engagement,
  type Row,
} from "./api";
import { ArtifactInspections } from "./ArtifactInspections";
import { inspectionSubmission } from "./artifactInspection";
import { resolveConsultationMessage } from "./companyConsultation";
import { supports } from "./compatibility";
import { Badge, Detail, Table, type Field } from "./components";
import { EvidenceContext } from "./EvidenceContext";
import { evidenceContextKey, recordedEvidenceContext } from "./evidenceContext";
import PopulationLineage from "./PopulationLineage";
import { lineageReference } from "./populationLineage";
import { recordSequence } from "./recordSequence";
import { RelatedWork } from "./RelatedWork";
import { resolveRelatedWork } from "./relatedWork";
import { ReviewFeedback } from "./ReviewFeedback";
import { FEEDBACK_DISPOSITIONS } from "./reviewFeedback";
import type { SavedViewReferenceDescriptor } from "./savedViews";
import {
  ReviewPassageAnchor,
  WorkpaperReviewAction,
} from "./WorkpaperPassageAnchor";
import {
  deferredPaper,
  loadWorkspaceDetail,
  paperVersion,
  workspaceContext,
} from "./workspaceDetail";
import {
  detailRequestKey,
  f,
  linked,
  select,
  workpaperFields,
  type DetailContext,
  type Section,
} from "./workspaceHelpers";

export function RecordDetailModal({
  engagement: e,
  bootstrap,
  detail,
  detailRead,
  detailCurrent,
  sourceContext,
  busy,
  selectedViewReference,
  savedViewsPanel,
  handoffsPanel,
  onDetail,
  onClose,
  onEdit,
  onRun,
  onNavigate,
  onError,
  onBusyChange,
  onEvidenceHandoff,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  detail: DetailContext;
  detailRead: { key: string; busy: boolean; error: string };
  detailCurrent: MutableRefObject<{
    engagement: Engagement | null;
    detail: DetailContext | null;
    viewer: string;
  }>;
  sourceContext: string;
  busy: boolean;
  selectedViewReference: SavedViewReferenceDescriptor | null;
  savedViewsPanel: ReactNode;
  handoffsPanel: ReactNode;
  onDetail: (next: DetailContext | null) => void;
  onClose: () => void;
  onEdit: (
    title: string,
    kind: string,
    fields: Field[],
    initial?: Record<string, unknown>,
    description?: string,
  ) => void;
  onRun: (kind: string, payload: Record<string, unknown>) => void;
  onNavigate: (next: Section) => void;
  onError: (msg: string) => void;
  onBusyChange: (value: boolean) => void;
  onEvidenceHandoff: (handoff: {
    key: string;
    artifactId: string;
    detail: DetailContext;
  }) => void;
}) {
  const download = (row: Row) => (
    <a
      className="text-link"
      href={artifactURL(e.id, str(row.artifact_id ?? row.id))}
    >
      Download original
    </a>
  );

  const neighbors = detail.sequence
    ? recordSequence(e, detail.kind, detail.sequence, detail.row.id)
    : null;

  const workpaperLoaded =
    detail.kind !== "workpaper" ||
    !deferredPaper(detail.row, detail.focusVersion);

  return (
    <Detail
      row={detail.row}
      title={str(detail.row.title ?? detail.row.name ?? detail.row.id)}
      onClose={onClose}
    >
      {detail.kind === "workpaper" &&
        deferredPaper(detail.row, detail.focusVersion) && (
          <p role={detailRead.error ? "alert" : "status"}>
            {detailRead.key ===
              detailRequestKey(e, detail, bootstrap.viewer.id) &&
            detailRead.error
              ? detailRead.error
              : "Loading the exact retained workpaper version. Its text is not yet loaded."}
          </p>
        )}
      {selectedViewReference &&
        workpaperLoaded &&
        (savedViewsPanel || handoffsPanel) && (
          <details className="detail-share-toggle">
            <summary>Bookmark or share this record</summary>
            {savedViewsPanel}
            {handoffsPanel}
          </details>
        )}
      {detail.returnToBoundSource && (
        <button type="button" onClick={onClose}>
          Back to bound source
        </button>
      )}
      {detail.returnTo && (
        <button
          type="button"
          onClick={() => {
            const back = detail.returnTo!;
            const collections: Record<string, string> = {
              control: "controls",
              task: "tasks",
              population: "populations",
              selection: "selections",
              artifact: "artifacts",
              workpaper: "workpapers",
            };
            const ref = {
              id: back.row.id,
              collection: collections[back.kind],
              ...(back.row.version !== undefined
                ? { version: back.row.version }
                : {}),
              ...(back.row.sha256 ? { sha256: back.row.sha256 } : {}),
            };
            const target = lineageReference(e, ref);
            if (target) {
              onDetail({ ...back, row: target.row });
              requestAnimationFrame(() => {
                const dialog =
                  document.querySelector<HTMLDialogElement>("dialog[open]");
                dialog?.focus({ preventScroll: true });
                if (dialog) dialog.scrollTop = 0;
              });
            } else {
              onError(
                "The original inspection context is no longer available at its pinned version.",
              );
            }
          }}
        >
          Back to {detail.returnTo.kind} {detail.returnTo.row.id}
        </button>
      )}
      {["control", "task"].includes(detail.kind) && (
        <RelatedWork
          key={sourceContext + ":" + detail.kind + ":" + detail.row.id}
          engagement={e}
          kind={detail.kind as "control" | "task"}
          objectId={detail.row.id}
          navigation={detail.relatedNavigation ?? { query: "", limits: {} }}
          onNavigationChange={(value) =>
            onDetail({
              ...detail,
              relatedContext: sourceContext,
              relatedNavigation: value,
            })
          }
          onOpen={(reference) => {
            const target = resolveRelatedWork(e, reference);
            if (target)
              onDetail({
                kind: target.kind,
                row: target.row,
                returnTo: detail.returnTo ?? detail,
                relatedReference: reference,
                relatedContext: sourceContext,
                ...(reference.collection === "workpapers"
                  ? { focusVersion: reference.version }
                  : {}),
              });
            requestAnimationFrame(() => {
              const dialog =
                document.querySelector<HTMLDialogElement>("dialog[open]");
              dialog?.focus({ preventScroll: true });
              if (dialog) dialog.scrollTop = 0;
            });
          }}
        />
      )}
      {["population", "selection"].includes(detail.kind) && (
        <PopulationLineage
          engagement={e}
          kind={detail.kind}
          row={detail.row}
          onOpen={(ref) => {
            const target = lineageReference(e, ref);
            if (target)
              onDetail({
                row: target.row,
                kind: target.kind,
                returnTo: detail,
                pinnedReference: ref,
                ...(ref.collection === "workpapers" &&
                typeof ref.version === "number"
                  ? { focusVersion: ref.version }
                  : {}),
              });
          }}
        />
      )}
      {neighbors && (
        <nav className="actions" aria-label="Inspect filtered records">
          <button
            disabled={!neighbors.previous}
            onClick={() => {
              if (neighbors.previous)
                onDetail({ ...detail, row: neighbors.previous });
            }}
          >
            Previous record
          </button>
          <span>
            Filtered list · {neighbors.position} of {neighbors.total}
          </span>
          <button
            disabled={!neighbors.next}
            onClick={() => {
              if (neighbors.next) onDetail({ ...detail, row: neighbors.next });
            }}
          >
            Next record
          </button>
        </nav>
      )}
      {detail.focusMessage &&
        (() => {
          const match = resolveConsultationMessage(e, detail.focusMessage);
          return match ? (
            <section aria-label="Exact referenced conversation message">
              <h3>Exact referenced message</h3>
              <p>
                {detail.focusMessage.message_id} · SHA256{" "}
                {detail.focusMessage.sha256}
              </p>
              <Badge>{human(match.message.claim_type ?? "statement")}</Badge>
              <blockquote>{str(match.message.content)}</blockquote>
              <p>
                The original exchange is retained. This reference does not
                establish whether a company statement is correct.
              </p>
            </section>
          ) : (
            <p>Referenced message is no longer available.</p>
          );
        })()}
      <div className="actions">
        {detail.kind === "workpaper" && (
          <section>
            {detail.focusVersion !== undefined && (
              <p>
                Showing explicitly linked workpaper version{" "}
                {detail.focusVersion}. Other versions are not substituted.
              </p>
            )}
            <p>
              Each saved revision is retained with its preparer and timestamps.
              Reviews identify the exact version reviewed.
            </p>
            {e.permissions?.some((p) => p === "learn" || p === "instruct") && (
              <button
                disabled={
                  busy || deferredPaper(detail.row, detail.focusVersion)
                }
                onClick={async () => {
                  const sourceKey = workspaceContext(e, bootstrap.viewer.id);
                  const key = detailRequestKey(e, detail, bootstrap.viewer.id);
                  let paper = detail.row;
                  try {
                    if (deferredPaper(paper)) {
                      onBusyChange(true);
                      paper = await loadWorkspaceDetail(
                        e,
                        "workpapers",
                        paper,
                        Number(paperVersion(paper)?.version),
                      );
                    }
                    if (
                      detailRequestKey(
                        detailCurrent.current.engagement,
                        detailCurrent.current.detail,
                        detailCurrent.current.viewer,
                      ) !== key
                    )
                      return;
                    onDetail(null);
                    onEdit(
                      "Save a new workpaper version",
                      "workpaper.update",
                      [
                        f("section", "Section", "text", false),
                        f("objective", "Objective", "textarea"),
                        f(
                          "procedures",
                          "Nature, timing and extent",
                          "textarea",
                        ),
                        f(
                          "text",
                          "Work performed and explanation",
                          "textarea",
                          false,
                        ),
                        f(
                          "artifact_id",
                          "Retained original artifact ID",
                          "text",
                          false,
                        ),
                        f("evidence_ids", "Evidence references", "text", false),
                        f("conclusion", "Conclusion and limitations", "textarea"),
                      ],
                      newWorkpaperVersion(paper),
                      "This creates a successor revision. Earlier versions and reviews remain available.",
                    );
                  } catch (err) {
                    if (
                      detailRequestKey(
                        detailCurrent.current.engagement,
                        detailCurrent.current.detail,
                        detailCurrent.current.viewer,
                      ) === key
                    )
                      onError((err as Error).message);
                  } finally {
                    if (
                      detailCurrent.current.engagement &&
                      workspaceContext(
                        detailCurrent.current.engagement,
                        detailCurrent.current.viewer,
                      ) === sourceKey
                    )
                      onBusyChange(false);
                  }
                }}
              >
                Save new version
              </button>
            )}
            <Table
              memoryKey={
                "versions:" +
                detail.row.id +
                (detail.focusVersion === undefined
                  ? ""
                  : ":pinned:" + detail.focusVersion)
              }
              rows={workpaperVersions(detail.row).filter(
                (version) =>
                  detail.focusVersion === undefined ||
                  version.version === detail.focusVersion,
              )}
              columns={[
                { key: "version", label: "Version" },
                { key: "actor", label: "Prepared by" },
                { key: "recorded_at", label: "Recorded at" },
                { key: "objective", label: "Objective" },
                { key: "procedures", label: "Procedures" },
                {
                  key: "text",
                  label: "Work performed",
                  searchValue: (version) => str(version.text),
                  render: (version) =>
                    deferredPaper(detail.row, Number(version.version)) ? (
                      <button
                        disabled={busy}
                        onClick={() =>
                          onDetail({
                            ...detail,
                            focusVersion: Number(version.version),
                          })
                        }
                      >
                        Load full text of version {String(version.version)}
                      </button>
                    ) : str(version.text).length <= 100_000 ? (
                      str(version.text)
                    ) : (
                      <details>
                        <summary>
                          Full retained work performed (
                          {Array.from(
                            str(version.text),
                          ).length.toLocaleString()}{" "}
                          characters)
                        </summary>
                        <pre className="retained-workpaper-text">
                          {str(version.text)}
                        </pre>
                      </details>
                    ),
                },
                {
                  key: "artifact_id",
                  label: "Original",
                  sortable: false,
                  render: (version) =>
                    version.artifact_id
                      ? download(version)
                      : "Structured record",
                },
                { key: "evidence_ids", label: "Evidence references" },
                { key: "task_ids", label: "Explicit procedure references" },
                { key: "conclusion", label: "Conclusion" },
                {
                  key: "id",
                  label: "Independent review",
                  sortable: false,
                  render: (version) =>
                    deferredPaper(detail.row, Number(version.version)) ? (
                      <button
                        disabled={busy}
                        onClick={() =>
                          onDetail({
                            ...detail,
                            focusVersion: Number(version.version),
                          })
                        }
                      >
                        Load this version before review
                      </button>
                    ) : canReviewWorkpaper(
                        detail.row,
                        bootstrap?.viewer.id,
                        e.permissions,
                        version,
                      ) ? (
                      <WorkpaperReviewAction
                        key={JSON.stringify([
                          bootstrap.viewer.id,
                          e.id,
                          e.revision,
                          e.permissions,
                          version.version,
                          version._workspace_version_sha256,
                        ])}
                        version={version}
                        supported={
                          bootstrap?.capabilities?.review_passage_anchors ===
                          true
                        }
                        disabled={busy}
                        onReview={(anchor) => {
                          const paper = detail.row;
                          onDetail(null);
                          onEdit(
                            `Review workpaper version ${version.version}`,
                            "review.comment",
                            [
                              f(
                                "comment",
                                "Independent review comment",
                                "textarea",
                              ),
                            ],
                            {
                              workpaper_id: paper.id,
                              workpaper_version: version.version,
                              ...(anchor ? { anchor } : {}),
                            },
                            "Your comment is pinned to this exact retained version. It does not replace the preparer's conclusion.",
                          );
                        }}
                      />
                    ) : (
                      "Independent reviewer required"
                    ),
                },
              ]}
            />
          </section>
        )}
        {detail.kind === "control" && (
          <>
            <button
              onClick={() => {
                onDetail(null);
                onNavigate("pbc");
              }}
            >
              Evidence requests
            </button>
            <button
              onClick={() => {
                onDetail(null);
                onNavigate("meetings");
              }}
            >
              Meet the owner
            </button>
            <button
              onClick={() => {
                onDetail(null);
                onNavigate("notes");
              }}
            >
              Linked notes
            </button>
          </>
        )}
        {detail.kind === "person" && (
          <button
            onClick={() => {
              const person = detail.row;
              onDetail(null);
              onEdit(
                "Meet this owner",
                "meeting.create",
                [
                  f("title", "Meeting subject"),
                  linked("control_id", "Control", e.controls),
                  f("purpose", "Topics", "textarea"),
                ],
                { person_id: person.id, mode: "immediate" },
              );
            }}
          >
            Request meeting
          </button>
        )}
        {detail.kind === "request" && (
          <>
            <button
              disabled={busy || detail.row.status !== "DRAFT"}
              onClick={() => {
                const requestID = detail.row.id;
                onDetail(null);
                onRun("pbc.issue", { request_id: requestID });
              }}
            >
              Issue initial request
            </button>
            <button
              onClick={() => {
                const r = detail.row;
                onDetail(null);
                onEdit(
                  "Follow up on evidence",
                  "pbc.followup",
                  [
                    f(
                      "message",
                      "Clarification or additional support",
                      "textarea",
                    ),
                    f("due_at", "Revised due date", "date"),
                  ],
                  { request_id: r.id },
                );
              }}
            >
              Request follow-up
            </button>
            <button
              onClick={() => {
                const r = detail.row;
                onDetail(null);
                onEdit(
                  "Update request disposition",
                  "pbc.update",
                  [
                    select("status", "Request status", [
                      "CLARIFICATION",
                      "ACCEPTED_FOR_PURPOSE",
                      "WITHDRAWN",
                      "CLOSED",
                    ]),
                    f("rationale", "Purpose-specific rationale", "textarea"),
                  ],
                  { request_id: r.id },
                );
              }}
            >
              Update request status
            </button>
          </>
        )}
        {detail.kind === "finding" && (
          <>
            <button
              onClick={() => {
                const finding = detail.row;
                onDetail(null);
                onEdit(
                  "Record prospective remediation retest",
                  "remediation.retest",
                  [
                    linked(
                      "remediation_id",
                      "Recorded remediation",
                      (finding.remediations ?? []) as Row[],
                    ),
                    f("test_date", "Test performed on", "date"),
                    f("period_start", "Retest coverage starts", "date"),
                    f("period_end", "Retest coverage ends", "date"),
                    f(
                      "procedures",
                      "Procedures actually performed",
                      "textarea",
                    ),
                    f("rationale", "Evidence and limitations", "textarea"),
                    f(
                      "evidence_ids",
                      "Available supporting artifact IDs",
                      "textarea",
                    ),
                    select("result", "Prospective retest disposition", [
                      "SUPPORTED_FOR_RETEST_PERIOD",
                      "EXCEPTION_REMAINS",
                      "INCONCLUSIVE",
                    ]),
                  ],
                  { finding_id: finding.id },
                  "The original finding and prior-period conclusion remain unchanged. A retest records only the new coverage and work performed.",
                );
              }}
            >
              Record prospective retest
            </button>
            <button
              onClick={() => {
                const r = detail.row;
                onDetail(null);
                onEdit(
                  "Record remediation or retest",
                  "remediation.record",
                  [
                    select("status", "Remediation state", [
                      "proposed",
                      "in_progress",
                      "implemented",
                      "awaiting_validation",
                      "validated_prospectively",
                      "ineffective",
                    ]),
                    f("action", "Action / retest performed", "textarea"),
                    f("due_at", "Due date", "date"),
                    f("evidence_ids", "New supporting evidence"),
                    f("period_start", "Retest coverage starts", "date"),
                    f("period_end", "Retest coverage ends", "date"),
                  ],
                  { finding_id: r.id },
                );
              }}
            >
              Remediation & retest
            </button>
            <button
              onClick={() => {
                const r = detail.row;
                onDetail(null);
                onEdit(
                  "Update finding",
                  "finding.update",
                  [
                    select("status", "Disposition", [
                      "open",
                      "disputed",
                      "awaiting_support",
                      "closed_with_limitation",
                      "closed_prospectively",
                    ]),
                    f(
                      "response",
                      "Management response / rationale",
                      "textarea",
                    ),
                  ],
                  { finding_id: r.id },
                );
              }}
            >
              Record disposition
            </button>
          </>
        )}
        {detail.kind === "review" && detail.row.kind === "EXPERIMENTAL_AI" && (
          <section className="experimental">
            <strong>{str(detail.row.warning)}</strong>
            <p>{str((detail.row.result as Row)?.text)}</p>
            {Array.isArray((detail.row.result as Row)?.findings) &&
              ((detail.row.result as Row).findings as Row[]).map(
                (finding, index) => (
                  <article key={index}>
                    <Badge>Experimental · {str(finding.category)}</Badge>
                    <h3>{str(finding.claim)}</h3>
                    {Boolean((finding.learner_excerpt as Row)?.text) && (
                      <blockquote>
                        <p>{str((finding.learner_excerpt as Row).text)}</p>
                        <cite>
                          {str((finding.learner_excerpt as Row).source_ref)}
                        </cite>
                      </blockquote>
                    )}
                    <p>Source references: {str(finding.source_refs)}</p>
                    <p>{str(finding.rationale)}</p>
                    <p>Uncertainty: {str(finding.uncertainty)}</p>
                    <p>
                      Suggested follow-up: {str(finding.suggested_followup)}
                    </p>
                  </article>
                ),
              )}
            {Array.isArray((detail.row.result as Row)?.observations) &&
              ((detail.row.result as Row).observations as Row[]).map((o, i) => (
                <p key={i}>
                  {str(o.text)}{" "}
                  <small>
                    Sources: {str(o.source_refs)} · Limitation:{" "}
                    {str(o.limitation)}
                  </small>
                </p>
              ))}
          </section>
        )}
        {detail.kind === "review" && (
          <>
            <ReviewPassageAnchor review={detail.row} />
            <ReviewFeedback
              engagement={e}
              review={detail.row}
              supported={supports(bootstrap.capabilities, "review_feedback")}
              busy={busy}
              viewerId={bootstrap.viewer.id}
              resolutionSupported={supports(
                bootstrap.capabilities,
                "review_independent_resolution",
              )}
              onResolveHuman={(payload) => {
                onDetail(null);
                onEdit(
                  "Resolve recorded review",
                  "review.resolve",
                  [
                    f(
                      "response",
                      "Resolution rationale and evidence checked",
                      "textarea",
                    ),
                  ],
                  payload,
                  "This separate reviewer action resolves the recorded comment against the current retained workpaper version. It preserves its origin, earlier comments and responses; it does not assert professional acceptance or accept any AI suggestion.",
                );
              }}
              onRespond={(payload) => {
                onDetail(null);
                onEdit(
                  "Record review feedback",
                  "review.resolve",
                  [
                    select("disposition", "Your response", [
                      ...FEEDBACK_DISPOSITIONS,
                    ]),
                    f(
                      "response",
                      "Response and supporting evidence",
                      "textarea",
                    ),
                  ],
                  payload,
                  "This records your response against the current review and workpaper pins. It does not close the review or change the original suggestion.",
                );
              }}
            />
          </>
        )}
        {detail.kind === "artifact" && (
          <>
            {download(detail.row)}
            <ArtifactInspections
              engagement={e}
              artifactId={detail.row.id}
              onRecord={
                !busy
                  ? (pins) =>
                      onEdit(
                        "Record an inspection",
                        "artifact.inspection.record",
                        [
                          f("locator", "Passage, page or section inspected"),
                          f("observation", "What you observed", "textarea"),
                          {
                            ...linked(
                              "task_id",
                              "Related procedure (optional)",
                              e.tasks.filter(
                                (t) =>
                                  t.status !== "NOT_APPLICABLE" &&
                                  t.status !== "EXCLUDED" &&
                                  t.applicable !== false,
                              ),
                            ),
                            required: false,
                          },
                        ],
                        pins,
                        `Original ${String(pins.artifact_id)} · version ${String(pins.version ?? "not separately recorded")} · SHA-256 ${String(pins.sha256)}. This is your attributed inspection note, not an automatic test result.`,
                      )
                  : undefined
              }
            />
            <EvidenceContext
              engagement={e}
              artifactId={detail.row.id}
              viewerId={bootstrap.viewer.id}
              onOpen={(ref) => {
                const target = lineageReference(e, { ...ref });
                if (target)
                  onDetail({
                    row: target.row,
                    kind: target.kind,
                    returnTo: detail,
                    pinnedReference: { ...ref },
                    ...(ref.version !== undefined
                      ? { focusVersion: ref.version }
                      : {}),
                  });
              }}
              onStartDraft={
                !busy
                  ? (selection) => {
                      const context = recordedEvidenceContext(
                        e,
                        selection.artifactId,
                      );
                      if (!context?.canDraft) return;
                      const handoff = {
                        key: evidenceContextKey(
                          e,
                          bootstrap.viewer.id,
                          selection.artifactId,
                        ),
                        artifactId: selection.artifactId,
                        detail,
                      };
                      onDetail(null);
                      onEdit(
                        "Assemble a workpaper",
                        "workpaper.add",
                        workpaperFields(e),
                        undefined,
                        "Your personal draft is restored first. Add the selected original explicitly; no conclusion is supplied.",
                      );
                      onEvidenceHandoff(handoff);
                    }
                  : undefined
              }
            />
          </>
        )}
        {detail.kind === "population" && (
          <button
            onClick={() => {
              const r = detail.row;
              onDetail(null);
              onEdit(
                "Select from this population",
                "population.select",
                [
                  select("method", "Method", [
                    "manual",
                    "simple_random",
                    "systematic",
                    "entire_population",
                  ]),
                  f(
                    "selected_ids",
                    "Selected IDs, one per line",
                    "textarea",
                    false,
                  ),
                  f("size", "Sample size", "number", false),
                  f("purpose", "Purpose and rationale", "textarea"),
                ],
                { population_id: r.id },
              );
            }}
          >
            Create linked selection
          </button>
        )}
      </div>
    </Detail>
  );
}

export { inspectionSubmission };
