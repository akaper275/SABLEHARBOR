import { useEffect, useState } from "react";
import { request, str, type Engagement, type Row } from "./api";
import { submitBackgroundJob, type BackgroundJob } from "./backgroundWork";

type VariantRecord = Record<string, unknown>;
type DraftDetail = {
  variant: VariantRecord;
  bindings?: Record<string, string>;
  validation?: {
    status?: string;
    structural?: string;
    playability?: string;
    professional_rubric?: string;
    errors?: Array<{ artifact_id?: string; error?: string } | string>;
    observations?: Array<Record<string, unknown>>;
  };
  critic?: {
    observations?: unknown[];
    summary?: string;
  };
};

function asArray(value: unknown): VariantRecord[] {
  return Array.isArray(value) ? (value as VariantRecord[]) : [];
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)) : [];
}

function splitLines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function splitComma(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function CustomAuthoring({
  engagement: e,
  busy,
  onCommand,
  backgroundKinds,
  onJobSubmitted,
}: {
  engagement: Engagement;
  busy: boolean;
  onCommand: (
    kind: string,
    payload: Record<string, unknown>,
  ) => void | Promise<unknown>;
  backgroundKinds?: string[];
  onJobSubmitted?: (job: BackgroundJob) => void;
}) {
  const configuration = e.configuration as { selections?: Row[] } | undefined;
  const selections = (configuration?.selections ?? []).filter(
    (s) => s.authoring_mode === "CUSTOM",
  );
  const [selected, setSelected] = useState(0),
    [text, setText] = useState(""),
    [control, setControl] = useState(""),
    [detail, setDetail] = useState<DraftDetail | null>(null),
    [editedVariant, setEditedVariant] = useState<VariantRecord | null>(null),
    [rawJSON, setRawJSON] = useState(""),
    [jsonError, setJsonError] = useState(""),
    [error, setError] = useState(""),
    [queuedNotice, setQueuedNotice] = useState(""),
    [submitting, setSubmitting] = useState(false),
    [elapsedSeconds, setElapsedSeconds] = useState(0),
    [consent, setConsent] = useState(false);

  useEffect(() => {
    if (!busy && !submitting) {
      setElapsedSeconds(0);
      return;
    }
    const timer = setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [busy, submitting]);

  if (!selections.length || e.phase !== "CONFIGURING") return null;
  const drafts = (e.custom_drafts ?? []) as Row[];
  const selectionCustomText =
    typeof selections[selected]?.custom_text === "string"
      ? String(selections[selected].custom_text)
      : "";
  const effectiveText = text || selectionCustomText;
  const authorInBackground = Boolean(
    backgroundKinds?.includes("scenario.custom.author"),
  );
  const editInBackground = Boolean(
    backgroundKinds?.includes("scenario.custom.edit"),
  );

  function updateVariant(mutator: (draft: VariantRecord) => void) {
    setEditedVariant((prev) => {
      if (!prev) return prev;
      const next = structuredClone(prev);
      mutator(next);
      setRawJSON(JSON.stringify(next, null, 2));
      setJsonError("");
      return next;
    });
  }

  async function submitAuthoring(
    kind: "scenario.custom.author" | "scenario.custom.edit",
    payload: Record<string, unknown>,
  ) {
    setError("");
    setQueuedNotice("");
    const useBackground =
      kind === "scenario.custom.author" ? authorInBackground : editInBackground;
    if (useBackground) {
      setSubmitting(true);
      try {
        const job = await submitBackgroundJob(e.id, {
          command_id: crypto.randomUUID(),
          expected_revision: e.revision,
          kind,
          payload,
        });
        onJobSubmitted?.(job);
        setQueuedNotice(
          kind === "scenario.custom.author"
            ? "Custom scenario authoring queued in background work."
            : "Custom scenario correction queued in background work.",
        );
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setSubmitting(false);
      }
      return;
    }
    setSubmitting(true);
    try {
      await onCommand(kind, payload);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="panel">
      <h2>Custom scenario workbench</h2>
      <p className="hint">
        Describe the case in plain language; deterministic checks and a separate
        critic run before explicit acceptance. Rubric remains UNVALIDATED.
      </p>
      <details className="limits-disclosure">
        <summary>Custom authoring limits</summary>
        <p>
          The local model produces private evidence recipes and playable paths;
          deterministic checks and a separate critic precede explicit
          instructor acceptance. The rubric remains professionally unvalidated.
        </p>
      </details>
      {!e.permissions?.includes("instruct") ? (
        <p>
          An instructor must author and accept these custom options before
          generation.
        </p>
      ) : (
        <>
          <label>
            Custom option
            <select
              value={selected}
              onChange={(v) => {
                setSelected(Number(v.target.value));
                setText("");
              }}
            >
              {selections.map((s, i) => (
                <option key={i} value={i}>
                  {str(s.selector_id)} / {str(s.option_id)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Bound control
            <select
              value={control}
              onChange={(v) => setControl(v.target.value)}
            >
              <option value="">Select scoped control</option>
              {e.controls.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.id} — {str(c.title)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Case intent / correction to the inspected draft
            <textarea
              value={effectiveText}
              onChange={(v) => setText(v.target.value)}
              maxLength={8000}
            />
          </label>
          <button
            disabled={
              busy ||
              submitting ||
              !control ||
              !effectiveText.trim() ||
              !e.capabilities.custom_authoring
            }
            onClick={() =>
              void submitAuthoring("scenario.custom.author", {
                selector_id: selections[selected].selector_id,
                option_id: selections[selected].option_id,
                control_id: control,
                text: effectiveText,
                prior_draft_id: detail
                  ? (detail.variant as Row)?.id
                  : undefined,
              })
            }
          >
            {busy || submitting
              ? "Authoring and checking…"
              : authorInBackground
                ? "Queue private draft revision"
                : "Author and validate private draft revision"}
          </button>
          {(busy || submitting) && (
            <div className="progress-status" role="status" aria-live="polite">
              <progress aria-label="Authoring custom scenario" />
              <span>
                Authoring and validating custom scenario ({elapsedSeconds}s)…
              </span>
            </div>
          )}
          {queuedNotice && <p role="status">{queuedNotice}</p>}
          <p className="hint">
            Failed validation preserves a reviewable draft without installing
            it.
          </p>
          {drafts.map((d) => {
            const isCurrent = detail && (detail.variant as Row)?.id === d.id;
            const validationErrors = detail?.validation?.errors ?? [];
            const validationObservations = detail?.validation?.observations ?? [];
            const criticObservations = detail?.critic?.observations ?? [];
            const mechanism =
              (editedVariant?.mechanism as VariantRecord | undefined) ?? {};
            const rubric =
              (editedVariant?.rubric as VariantRecord | undefined) ?? {};
            const facts = asArray(editedVariant?.facts);
            const actors = asArray(editedVariant?.actor_knowledge);
            const artifacts = asArray(editedVariant?.artifacts);
            const events = asArray(editedVariant?.events);
            const playablePaths = asArray(editedVariant?.playable_paths);

            return (
              <div key={d.id}>
                <strong>{d.id}</strong> · {str(d.status)} · engineering{" "}
                {str(d.bounded_validation)} · critic observations{" "}
                {str(d.critic_observations)}{" "}
                <button
                  disabled={busy || submitting}
                  onClick={async () => {
                    try {
                      const loaded = await request<DraftDetail>(
                        `/api/engagements/${e.id}/custom-drafts/${d.id}`,
                      );
                      const cloned = structuredClone(loaded.variant);
                      setDetail(loaded);
                      setEditedVariant(cloned);
                      setRawJSON(JSON.stringify(cloned, null, 2));
                      setJsonError("");
                      setConsent(false);
                      setError("");
                    } catch (ex) {
                      setError((ex as Error).message);
                    }
                  }}
                >
                  Inspect private draft
                </button>
                {isCurrent && detail && editedVariant && (
                  <>
                    <section
                      className="custom-draft-summary"
                      aria-label="Validation and critic summary"
                    >
                      <h3>Validation &amp; critic summary</h3>
                      <p>
                        Validation status:{" "}
                        <strong>
                          {str(detail.validation?.status ?? d.bounded_validation)}
                        </strong>{" "}
                        · Structural: {str(detail.validation?.structural)} ·
                        Rubric:{" "}
                        {str(detail.validation?.professional_rubric ?? "UNVALIDATED")}
                      </p>
                      {detail.bindings && (
                        <p className="hint">
                          Bound control {str(detail.bindings.control_id)} ·
                          Boundary {str(detail.bindings.boundary)} · Owner{" "}
                          {str(detail.bindings.owner)} · Reviewer{" "}
                          {str(detail.bindings.reviewer)} · Custodian{" "}
                          {str(detail.bindings.custodian)} (
                          {str(detail.bindings.period_start)} –{" "}
                          {str(detail.bindings.period_end)})
                        </p>
                      )}
                      {validationErrors.length > 0 && (
                        <ul className="error">
                          {validationErrors.map((errItem, idx) => (
                            <li key={idx}>
                              {typeof errItem === "string"
                                ? errItem
                                : `${str(errItem.artifact_id)}: ${str(errItem.error)}`}
                            </li>
                          ))}
                        </ul>
                      )}
                      {validationObservations.length > 0 && (
                        <div>
                          <strong>Validation observations</strong>
                          <ul>
                            {validationObservations.map((obs, idx) => (
                              <li key={idx}>
                                {str(obs.artifact_id)} · {str(obs.kind)} ·{" "}
                                {str(obs.date)}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {criticObservations.length > 0 ? (
                        <div>
                          <strong>Critic observations</strong>
                          <ul>
                            {criticObservations.map((obs, idx) => (
                              <li key={idx}>
                                {typeof obs === "string"
                                  ? obs
                                  : JSON.stringify(obs)}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : (
                        <p className="hint">0 critic observations reported.</p>
                      )}
                      <details>
                        <summary>Raw draft JSON</summary>
                        <pre className="json-preview">
                          {JSON.stringify(detail, null, 2)}
                        </pre>
                      </details>
                    </section>

                    <details open>
                      <summary>Instructor structured correction</summary>
                      <p className="hint">
                        Edits create a new private revision requiring fresh
                        checks, critic review, and explicit acceptance.
                      </p>

                      <fieldset>
                        <legend>Title &amp; mechanism</legend>
                        <label>
                          Scenario title
                          <input
                            value={String(editedVariant.title ?? "")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                draft.title = ev.target.value;
                              })
                            }
                          />
                        </label>
                        <label>
                          Cause
                          <textarea
                            rows={2}
                            value={String(mechanism.cause ?? "")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const m = (draft.mechanism ?? {}) as VariantRecord;
                                m.cause = ev.target.value;
                                draft.mechanism = m;
                              })
                            }
                          />
                        </label>
                        <label>
                          Process
                          <input
                            value={String(mechanism.process ?? "")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const m = (draft.mechanism ?? {}) as VariantRecord;
                                m.process = ev.target.value;
                                draft.mechanism = m;
                              })
                            }
                          />
                        </label>
                        <label>
                          Objective
                          <input
                            value={String(mechanism.objective ?? "")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const m = (draft.mechanism ?? {}) as VariantRecord;
                                m.objective = ev.target.value;
                                draft.mechanism = m;
                              })
                            }
                          />
                        </label>
                        <label>
                          Failure type
                          <input
                            value={String(mechanism.failure_type ?? "")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const m = (draft.mechanism ?? {}) as VariantRecord;
                                m.failure_type = ev.target.value;
                                draft.mechanism = m;
                              })
                            }
                          />
                        </label>
                        <label>
                          Control domains (comma-separated)
                          <input
                            value={asStringArray(mechanism.control_domains).join(
                              ", ",
                            )}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const m = (draft.mechanism ?? {}) as VariantRecord;
                                m.control_domains = splitComma(ev.target.value);
                                draft.mechanism = m;
                              })
                            }
                          />
                        </label>
                      </fieldset>

                      <fieldset>
                        <legend>Facts ({facts.length})</legend>
                        {facts.map((fact, idx) => (
                          <div className="scenario-item" key={idx}>
                            <label>
                              Fact ID
                              <input
                                value={String(fact.id ?? "")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.facts)[idx].id =
                                      ev.target.value;
                                  })
                                }
                              />
                            </label>
                            <label>
                              Source class
                              <select
                                value={String(
                                  fact.source_class ?? "SYNTHETIC_SCENARIO_FACT",
                                )}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.facts)[idx].source_class =
                                      ev.target.value;
                                  })
                                }
                              >
                                <option value="SYNTHETIC_SCENARIO_FACT">
                                  SYNTHETIC_SCENARIO_FACT
                                </option>
                                <option value="FICTIONAL_POLICY">
                                  FICTIONAL_POLICY
                                </option>
                              </select>
                            </label>
                            <label>
                              Visibility
                              <select
                                value={String(fact.visibility ?? "PRIVATE")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.facts)[idx].visibility =
                                      ev.target.value;
                                  })
                                }
                              >
                                <option value="PRIVATE">PRIVATE</option>
                                <option value="ON_REQUEST">ON_REQUEST</option>
                              </select>
                            </label>
                            <label>
                              Statement
                              <textarea
                                rows={2}
                                value={String(fact.statement ?? "")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.facts)[idx].statement =
                                      ev.target.value;
                                  })
                                }
                              />
                            </label>
                            <button
                              type="button"
                              disabled={facts.length <= 1}
                              onClick={() =>
                                updateVariant((draft) => {
                                  draft.facts = asArray(draft.facts).filter(
                                    (_, i) => i !== idx,
                                  );
                                })
                              }
                            >
                              Remove fact {String(fact.id ?? idx + 1)}
                            </button>
                          </div>
                        ))}
                        <button
                          type="button"
                          onClick={() =>
                            updateVariant((draft) => {
                              const list = asArray(draft.facts);
                              draft.facts = [
                                ...list,
                                {
                                  id: `F-${list.length + 1}`,
                                  statement: "",
                                  source_class: "SYNTHETIC_SCENARIO_FACT",
                                  visibility: "PRIVATE",
                                },
                              ];
                            })
                          }
                        >
                          Add fact
                        </button>
                      </fieldset>

                      <fieldset>
                        <legend>Actor knowledge ({actors.length})</legend>
                        {actors.map((actor, idx) => (
                          <div className="scenario-item" key={idx}>
                            <label>
                              Role / reference
                              <input
                                value={String(
                                  actor.role_ref ?? actor.role ?? "",
                                )}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.actor_knowledge)[
                                      idx
                                    ].role_ref = ev.target.value;
                                  })
                                }
                              />
                            </label>
                            <label>
                              Known fact IDs (comma-separated)
                              <input
                                value={asStringArray(
                                  actor.knows_fact_ids,
                                ).join(", ")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.actor_knowledge)[
                                      idx
                                    ].knows_fact_ids = splitComma(
                                      ev.target.value,
                                    );
                                  })
                                }
                              />
                            </label>
                            <label>
                              Beliefs (one per line)
                              <textarea
                                rows={2}
                                value={asStringArray(actor.beliefs).join("\n")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.actor_knowledge)[
                                      idx
                                    ].beliefs = splitLines(ev.target.value);
                                  })
                                }
                              />
                            </label>
                          </div>
                        ))}
                      </fieldset>

                      <fieldset>
                        <legend>Artifacts ({artifacts.length})</legend>
                        {artifacts.map((artifact, idx) => {
                          const recipe =
                            (artifact.recipe as VariantRecord | undefined) ??
                            {};
                          return (
                            <div className="scenario-item" key={idx}>
                              <label>
                                Artifact ID
                                <input
                                  value={String(artifact.id ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.artifacts)[idx].id =
                                        ev.target.value;
                                    })
                                  }
                                />
                              </label>
                              <label>
                                Filename
                                <input
                                  value={String(artifact.name ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.artifacts)[idx].name =
                                        ev.target.value;
                                    })
                                  }
                                />
                              </label>
                              <label>
                                Available on (YYYY-MM-DD)
                                <input
                                  value={String(artifact.available_on ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.artifacts)[
                                        idx
                                      ].available_on = ev.target.value;
                                    })
                                  }
                                />
                              </label>
                              <label>
                                Recipe title
                                <input
                                  value={String(recipe.title ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      const item = asArray(draft.artifacts)[idx];
                                      const rec = (item.recipe ??
                                        {}) as VariantRecord;
                                      rec.title = ev.target.value;
                                      item.recipe = rec;
                                    })
                                  }
                                />
                              </label>
                              <label>
                                Recipe summary
                                <textarea
                                  rows={2}
                                  value={String(recipe.summary ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      const item = asArray(draft.artifacts)[idx];
                                      const rec = (item.recipe ??
                                        {}) as VariantRecord;
                                      rec.summary = ev.target.value;
                                      item.recipe = rec;
                                    })
                                  }
                                />
                              </label>
                            </div>
                          );
                        })}
                      </fieldset>

                      <fieldset>
                        <legend>Events ({events.length})</legend>
                        {events.map((eventItem, idx) => {
                          const effects = asArray(eventItem.effects);
                          return (
                            <div className="scenario-item" key={idx}>
                              <label>
                                Event ID
                                <input
                                  value={String(eventItem.id ?? "")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.events)[idx].id =
                                        ev.target.value;
                                    })
                                  }
                                />
                              </label>
                              <label>
                                Trigger
                                <select
                                  value={String(eventItem.trigger ?? "REQUEST")}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.events)[idx].trigger =
                                        ev.target.value;
                                    })
                                  }
                                >
                                  <option value="REQUEST">REQUEST</option>
                                  <option value="FOLLOWUP">FOLLOWUP</option>
                                  <option value="CLOCK">CLOCK</option>
                                </select>
                              </label>
                              <label>
                                Offset business days
                                <input
                                  type="number"
                                  min={0}
                                  value={Number(
                                    eventItem.offset_business_days ?? 0,
                                  )}
                                  onChange={(ev) =>
                                    updateVariant((draft) => {
                                      asArray(draft.events)[
                                        idx
                                      ].offset_business_days = Math.max(
                                        0,
                                        Math.trunc(Number(ev.target.value) || 0),
                                      );
                                    })
                                  }
                                />
                              </label>
                              {effects[0] && (
                                <label>
                                  Primary operation
                                  <select
                                    value={String(
                                      effects[0].operation ?? "release_artifact",
                                    )}
                                    onChange={(ev) =>
                                      updateVariant((draft) => {
                                        const item = asArray(draft.events)[idx];
                                        const list = asArray(item.effects);
                                        if (list[0]) {
                                          list[0].operation = ev.target.value;
                                        }
                                      })
                                    }
                                  >
                                    <option value="release_artifact">
                                      release_artifact
                                    </option>
                                    <option value="statement">statement</option>
                                    <option value="scope_change">
                                      scope_change
                                    </option>
                                    <option value="availability">
                                      availability
                                    </option>
                                    <option value="record_change">
                                      record_change
                                    </option>
                                  </select>
                                </label>
                              )}
                            </div>
                          );
                        })}
                      </fieldset>

                      <fieldset>
                        <legend>Playable paths &amp; rubric</legend>
                        {playablePaths.map((pathItem, idx) => (
                          <div className="scenario-item" key={idx}>
                            <label>
                              Path ID
                              <input
                                value={String(pathItem.id ?? "")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.playable_paths)[idx].id =
                                      ev.target.value;
                                  })
                                }
                              />
                            </label>
                            <label>
                              Terminal state
                              <select
                                value={String(
                                  pathItem.terminal_state ??
                                    "SUPPORTED_CONCLUSION",
                                )}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.playable_paths)[
                                      idx
                                    ].terminal_state = ev.target.value;
                                  })
                                }
                              >
                                <option value="SUPPORTED_CONCLUSION">
                                  SUPPORTED_CONCLUSION
                                </option>
                                <option value="SUPPORTED_LIMITATION">
                                  SUPPORTED_LIMITATION
                                </option>
                                <option value="REMEDIATION_AND_RETEST">
                                  REMEDIATION_AND_RETEST
                                </option>
                                <option value="QUALIFIED_FINDING">
                                  QUALIFIED_FINDING
                                </option>
                              </select>
                            </label>
                            <label>
                              Actions (comma-separated)
                              <input
                                value={asStringArray(pathItem.actions).join(
                                  ", ",
                                )}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.playable_paths)[idx].actions =
                                      splitComma(ev.target.value);
                                  })
                                }
                              />
                            </label>
                            <label>
                              Rationale
                              <textarea
                                rows={2}
                                value={String(pathItem.rationale ?? "")}
                                onChange={(ev) =>
                                  updateVariant((draft) => {
                                    asArray(draft.playable_paths)[
                                      idx
                                    ].rationale = ev.target.value;
                                  })
                                }
                              />
                            </label>
                          </div>
                        ))}
                        <label>
                          Supported conclusions (one per line)
                          <textarea
                            rows={3}
                            value={asStringArray(
                              rubric.supported_conclusions,
                            ).join("\n")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const r = (draft.rubric ?? {}) as VariantRecord;
                                r.supported_conclusions = splitLines(
                                  ev.target.value,
                                );
                                draft.rubric = r;
                              })
                            }
                          />
                        </label>
                        <label>
                          Acceptable alternatives (one per line)
                          <textarea
                            rows={3}
                            value={asStringArray(
                              rubric.acceptable_alternatives,
                            ).join("\n")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const r = (draft.rubric ?? {}) as VariantRecord;
                                r.acceptable_alternatives = splitLines(
                                  ev.target.value,
                                );
                                draft.rubric = r;
                              })
                            }
                          />
                        </label>
                        <label>
                          Unsupported guesses (one per line)
                          <textarea
                            rows={3}
                            value={asStringArray(
                              rubric.unsupported_guesses,
                            ).join("\n")}
                            onChange={(ev) =>
                              updateVariant((draft) => {
                                const r = (draft.rubric ?? {}) as VariantRecord;
                                r.unsupported_guesses = splitLines(
                                  ev.target.value,
                                );
                                draft.rubric = r;
                              })
                            }
                          />
                        </label>
                      </fieldset>

                      <details>
                        <summary>Advanced raw JSON (optional)</summary>
                        <textarea
                          aria-label="Private scenario JSON correction"
                          rows={16}
                          value={rawJSON}
                          onChange={(v) => {
                            const nextRaw = v.target.value;
                            setRawJSON(nextRaw);
                            try {
                              const parsed: unknown = JSON.parse(nextRaw);
                              if (
                                !parsed ||
                                typeof parsed !== "object" ||
                                Array.isArray(parsed)
                              ) {
                                setJsonError(
                                  "Scenario variant JSON must be an object.",
                                );
                                return;
                              }
                              setEditedVariant(parsed as VariantRecord);
                              setJsonError("");
                            } catch (ex) {
                              setJsonError((ex as Error).message);
                            }
                          }}
                        />
                        {jsonError && <p role="alert">{jsonError}</p>}
                      </details>

                      <button
                        disabled={
                          busy ||
                          submitting ||
                          !control ||
                          !effectiveText.trim() ||
                          Boolean(jsonError)
                        }
                        onClick={() =>
                          void submitAuthoring("scenario.custom.edit", {
                            selector_id: d.selector_id,
                            option_id: d.option_id,
                            prior_draft_id: d.id,
                            control_id: control,
                            text: effectiveText,
                            variant: editedVariant,
                          })
                        }
                      >
                        {editInBackground
                          ? "Queue corrected private revision"
                          : "Validate corrected private revision"}
                      </button>
                    </details>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={consent}
                        onChange={(v) => setConsent(v.target.checked)}
                      />
                      I reviewed the evidence, actor/date coherence, playable
                      paths and alternatives. Accept for this scoped training
                      engagement, without professional rubric validation.
                    </label>
                    <button
                      disabled={
                        busy ||
                        submitting ||
                        !consent ||
                        d.status === "ACCEPTED" ||
                        d.bounded_validation !== "PASS" ||
                        d.critic_observations !== 0
                      }
                      onClick={() =>
                        void onCommand("scenario.custom.accept", {
                          draft_id: d.id,
                          accept: true,
                        })
                      }
                    >
                      Accept scoped draft
                    </button>
                  </>
                )}
              </div>
            );
          })}
          {error && <p role="alert">{error}</p>}
        </>
      )}
    </section>
  );
}
