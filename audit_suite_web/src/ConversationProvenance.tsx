import { str, type Engagement, type Row } from "./api";
import type { SourcePin } from "./meetingSources";
import {
  resolveCitationTarget,
  retainedPinArtifacts,
} from "./conversationProvenance";
export function ConversationProvenance({
  engagement: e,
  message: m,
  onPreview,
}: {
  engagement: Engagement;
  message: Row;
  onPreview: (kind: string, row: Row) => void;
}) {
  const pins = Array.isArray(m.source_records)
    ? (m.source_records as SourcePin[])
    : [];
  const citations = Array.isArray(m.source_refs)
    ? (m.source_refs.filter((x) => typeof x === "string") as string[])
    : [];
  const actions = Array.isArray(m.action_receipts)
    ? (m.action_receipts as Row[])
    : [];
  return (
    <>
      {pins.length > 0 && (
        <details>
          <summary>
            Exact source records selected for this question ({pins.length})
          </summary>
          <p className="hint">
            Original selected versions (fixed at question time).
          </p>
          <ul>
            {pins.map((pin, i) => {
              const artifacts = retainedPinArtifacts(e, pin);
              return (
                <li key={i}>
                  {pin.system_id} / {pin.record_id} · Version {pin.version} ·
                  SHA256 <code>{pin.sha256}</code>
                  {artifacts.map((a) => (
                    <button
                      type="button"
                      key={a.id}
                      onClick={() => onPreview("artifact", a)}
                    >
                      Open retained original {a.id}
                    </button>
                  ))}
                  {!artifacts.length && (
                    <p className="hint">
                      No matching retained original in this workspace.
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        </details>
      )}
      {citations.length > 0 && (
        <details>
          <summary>
            Source references recorded with this reply ({citations.length})
          </summary>
          <p className="hint">
            Source context identifiers (not an evidence sufficiency assessment).
          </p>
          <ul>
            {citations.map((id) => {
              const target = resolveCitationTarget(e, id, pins);
              return (
                <li key={id}>
                  {target ? (
                    <button
                      type="button"
                      className="text-link"
                      onClick={() => onPreview(target.kind, target.row)}
                    >
                      {id} · {target.label}
                    </button>
                  ) : (
                    <>
                      <code>{id}</code>{" "}
                      <small>(not retained in workspace)</small>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </details>
      )}
      {actions.map((receipt, index) => {
        const linked = e.requests.find((r) => r.id === receipt.request_id);
        return (
          <div className="action-receipt" key={index}>
            <p>
              {receipt.executed === true
                ? "Executed scoped action"
                : receipt.executed === false
                  ? "Action not executed"
                  : "Recorded action"}
              : {str(receipt.kind)} · {str(receipt.status)}
            </p>
            <p>Authority: {str(receipt.authority) || "Not recorded"}</p>
            {Boolean(receipt.reason) && (
              <p>Recorded reason: {str(receipt.reason)}</p>
            )}
            {linked ? (
              <button
                type="button"
                onClick={() => onPreview("request", linked)}
              >
                Open affected request {linked.id}
              </button>
            ) : (
              Boolean(receipt.request_id) && (
                <p>
                  Request {str(receipt.request_id)} is unavailable in this
                  workspace.
                </p>
              )
            )}
          </div>
        );
      })}
    </>
  );
}
