import type { RefObject } from "react";
import {
  artifactURL,
  str,
  workpaperVersions,
  type Bootstrap,
  type Engagement,
  type Row,
} from "./api";
import BoundInstructorKey from "./BoundInstructorKey";
import { supports } from "./compatibility";
import { Badge, Table, type Field } from "./components";
import { InstructorAssistance } from "./InstructorAssistance";
import { assistancePointer } from "./instructorAssistance";
import { InstructorDebrief } from "./InstructorDebrief";
import InstructorKey from "./InstructorKey";
import { lineageReference } from "./populationLineage";
import RetainedPanel from "./RetainedPanel";
import { UploadControls } from "./UploadControls";
import { f, select, workpaperFields, type DetailContext } from "./workspaceHelpers";

export type ReviewDeskMode = "auditor" | "instructor";

export function WorkpapersReviewSection({
  active,
  engagement: e,
  bootstrap,
  busy,
  sourceContext,
  reviewDesk,
  onReviewDeskChange,
  referenceSelection,
  onReferenceSelectionChange,
  uploadKind,
  setUploadKind,
  uploadLink,
  setUploadLink,
  uploadRef,
  onUpload,
  onRun,
  onEdit,
  onDetail,
  onOpenEngagement,
  onOpenExperimentalConsent,
}: {
  active: boolean;
  engagement: Engagement;
  bootstrap: Bootstrap;
  busy: boolean;
  sourceContext: string;
  reviewDesk: ReviewDeskMode;
  onReviewDeskChange: (mode: ReviewDeskMode) => void;
  referenceSelection: {
    engagementId: string;
    viewerId: string;
    revision: number;
    currentId?: string;
    legacyId?: string;
  } | null;
  onReferenceSelectionChange: (next: {
    engagementId: string;
    viewerId: string;
    revision: number;
    currentId?: string;
    legacyId?: string;
  }) => void;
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
  onOpenEngagement: (id: string) => Promise<void>;
  onOpenExperimentalConsent: () => void;
}) {
  const canInstruct = Boolean(e.permissions?.includes("instruct"));
  const showInstructorDesk = canInstruct && reviewDesk === "instructor";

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
      {active && canInstruct && (
        <div
          className="desk-tabs"
          role="tablist"
          aria-label="Workpapers and instructor mode"
        >
          <button
            type="button"
            role="tab"
            aria-selected={reviewDesk === "auditor"}
            className={reviewDesk === "auditor" ? "active" : ""}
            onClick={() => onReviewDeskChange("auditor")}
          >
            Auditor workpapers
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={reviewDesk === "instructor"}
            className={reviewDesk === "instructor" ? "active" : ""}
            onClick={() => onReviewDeskChange("instructor")}
          >
            Instructor desk <Badge>INSTRUCTOR ONLY · ANSWER KEYS</Badge>
          </button>
        </div>
      )}

      <RetainedPanel
        key={sourceContext + ":bound-key"}
        active={active && showInstructorDesk}
      >
        {canInstruct && bootstrap.capabilities.bound_instructor_keys && (
          <BoundInstructorKey
            referenceCurrent={
              referenceSelection?.engagementId === e.id &&
              referenceSelection.viewerId === bootstrap.viewer.id &&
              referenceSelection.revision === e.revision
                ? referenceSelection.currentId
                : undefined
            }
            onReferenceLegacy={(id) => {
              onReferenceSelectionChange({
                engagementId: e.id,
                viewerId: bootstrap.viewer.id,
                revision: e.revision,
                legacyId: id,
              });
              onReviewDeskChange("instructor");
            }}
            assessmentsEnabled={
              bootstrap.capabilities.instructor_assessments === true
            }
            savedViewsEnabled={
              bootstrap.capabilities.instructor_key_views === true
            }
            engagement={e}
            viewerId={bootstrap.viewer.id}
            onPreview={(artifact) => {
              if (!e.permissions?.includes("instruct")) return;
              const ref = {
                id: artifact.id,
                collection: "artifacts",
                sha256: artifact.sha256,
                version: artifact.version,
              };
              const target = lineageReference(e, ref);
              if (target)
                onDetail({
                  kind: "artifact",
                  row: target.row,
                  pinnedReference: ref,
                  returnToBoundSource: true,
                });
            }}
          />
        )}
      </RetainedPanel>

      {active && showInstructorDesk && (
        <section className="instructor-desk" aria-label="Instructor desk">
          <div className="alert" role="status">
            <strong>Instructor desk</strong> · Authored keys and debrief tools
            stay separate from auditor workpapers.
          </div>
          <InstructorDebrief
            engagement={e}
            viewerId={bootstrap.viewer.id}
            supported={bootstrap.capabilities.instructor_debriefs === true}
          />
          <InstructorAssistance
            engagement={e}
            viewerId={bootstrap.viewer.id}
            supported={bootstrap.capabilities.instructor_releases === true}
            mode="instructor"
            onReloadContext={() => onOpenEngagement(e.id)}
          />
          {supports(
            bootstrap.capabilities,
            "instructor_reference_library",
          ) && (
            <InstructorKey
              referenceLegacy={
                referenceSelection?.engagementId === e.id &&
                referenceSelection.viewerId === bootstrap.viewer.id &&
                referenceSelection.revision === e.revision
                  ? referenceSelection.legacyId
                  : undefined
              }
              onReferenceCurrent={(id) => {
                onReferenceSelectionChange({
                  engagementId: e.id,
                  viewerId: bootstrap.viewer.id,
                  revision: e.revision,
                  currentId: id,
                });
                onReviewDeskChange("instructor");
              }}
              viewerId={bootstrap.viewer.id}
              savedViewsEnabled={
                bootstrap.capabilities.instructor_key_views === true
              }
              key={bootstrap.viewer.id + ":" + e.id}
              engagement={e}
            />
          )}
        </section>
      )}

      {active && !showInstructorDesk && (
        <>
          <InstructorAssistance
            engagement={e}
            viewerId={bootstrap.viewer.id}
            supported={bootstrap.capabilities.instructor_releases === true}
            mode="learner"
            onOpenPointer={(pointer) => {
              const ref = assistancePointer(e, pointer);
              const target = ref && lineageReference(e, ref);
              if (target)
                onDetail({
                  kind: target.kind,
                  row: target.row,
                  pinnedReference: ref,
                });
            }}
          />
          <div className="review-intro">
            <div>
              <h2>Offline review packages</h2>
              <p>
                Keep firm-native files and their versions. Export a complete
                offline package for a human reviewer.
              </p>
              <div className="actions">
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => onRun("review.export", { edition: "learner" })}
                >
                  Export for human review
                </button>
                {bootstrap.viewer.roles.some((r) =>
                  ["trainer", "reviewer", "instructor", "admin"].includes(
                    r.toLowerCase(),
                  ),
                ) && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      onRun("review.export", { edition: "reviewer" })
                    }
                  >
                    Private reviewer edition
                  </button>
                )}
              </div>
            </div>
            <aside>
              <h3>Experimental AI review</h3>
              <p>
                Suggestions may be wrong. Source support and professional
                judgment remain separate.
              </p>
              <button
                disabled={!e.capabilities.experimental_review || busy}
                onClick={onOpenExperimentalConsent}
              >
                Review experimental disclosure
              </button>
              {!e.capabilities.experimental_review && (
                <small>
                  A model provider is not configured. Human review remains
                  available.
                </small>
              )}
            </aside>
          </div>
          <div className="actions">
            <button
              onClick={() =>
                onEdit(
                  "Assemble a workpaper",
                  "workpaper.add",
                  workpaperFields(e),
                )
              }
            >
              New structured workpaper
            </button>
            <button
              onClick={() =>
                onEdit(
                  "Post-scenario feedback",
                  "survey.submit",
                  [
                    select("realism", "Realism", ["1", "2", "3", "4", "5"]),
                    select("clarity", "Clarity", ["1", "2", "3", "4", "5"]),
                    select("usability", "Usability", ["1", "2", "3", "4", "5"]),
                    {
                      ...select("evidence_quality", "Evidence quality", [
                        "1",
                        "2",
                        "3",
                        "4",
                        "5",
                      ]),
                      required: false,
                    },
                    {
                      ...select(
                        "persona_consistency",
                        "Company response consistency",
                        ["1", "2", "3", "4", "5"],
                      ),
                      required: false,
                    },
                    {
                      ...select(
                        "feedback_usefulness",
                        "Review feedback usefulness",
                        ["1", "2", "3", "4", "5"],
                      ),
                      required: false,
                    },
                    select("challenge", "Challenge", [
                      "too_low",
                      "appropriate",
                      "too_high",
                    ]),
                    f(
                      "defect_reference",
                      "Affected control / request",
                      "text",
                      false,
                    ),
                    f("feedback", "Feedback and defects", "textarea"),
                  ],
                  undefined,
                  "Feedback stays with this private engagement; it is not automatically sent or used for model training.",
                )
              }
            >
              Complete feedback survey
            </button>
          </div>
          <Table
            memoryKey="workpapers"
            rows={e.workpapers.map((paper) => ({
              ...paper,
              ...workpaperVersions(paper).at(-1),
              id: paper.id,
              versions: paper.versions,
            }))}
            onOpen={(r, sequence) =>
              onDetail({ row: r, kind: "workpaper", sequence })
            }
            columns={[
              { key: "id", label: "Workpaper" },
              { key: "title", label: "Title" },
              { key: "section", label: "Section" },
              { key: "version", label: "Version" },
              { key: "status", label: "Assembly status" },
              {
                key: "artifact_id",
                label: "Original",
                sortable: false,
                render: (r) =>
                  r.artifact_id ? download(r) : "Structured record",
              },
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
          <h2>Review and correction history</h2>
          <Table
            memoryKey="reviews"
            rows={e.reviews}
            onOpen={(r, sequence) =>
              onDetail({ row: r, kind: "review", sequence })
            }
            columns={[
              { key: "id", label: "Review" },
              { key: "kind", label: "Review type" },
              { key: "status", label: "Disposition" },
              {
                key: "comment",
                label: "Observation",
                render: (r) =>
                  str(r.comment ?? (r.result as Row)?.text ?? r.claim),
                searchValue: (r) =>
                  str(r.comment ?? (r.result as Row)?.text ?? r.claim),
              },
              { key: "workpaper_version", label: "Reviewed version" },
              { key: "evidence_ids", label: "Supporting references" },
              { key: "experimental", label: "Experimental" },
            ]}
          />
          <h2>Available exports</h2>
          <Table
            memoryKey="exports"
            rows={e.artifacts.filter((a) => a.kind === "export")}
            columns={[
              { key: "name", label: "Package" },
              { key: "edition", label: "Audience" },
              { key: "created_at", label: "Created" },
              { key: "id", label: "Download", sortable: false, render: download },
            ]}
          />
        </>
      )}
    </>
  );
}
