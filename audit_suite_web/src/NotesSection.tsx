import { human, str, type Engagement, type Row } from "./api";
import { Badge, Empty, type Field } from "./components";
import { NoteProvenance } from "./NoteProvenance";
import { f, linked, type DetailContext } from "./workspaceHelpers";

export function NotesSection({
  engagement: e,
  query,
  onQueryChange,
  onEdit,
  onDetail,
}: {
  engagement: Engagement;
  query: string;
  onQueryChange: (value: string) => void;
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
        <label className="search">
          Search central notes
          <input
            type="search"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Control, participant or phrase"
          />
        </label>
        <button
          onClick={() =>
            onEdit("Add a learner observation", "note.create", [
              linked("control_id", "Control", e.controls),
              f("title", "Subject"),
              f("text", "Observation", "textarea"),
              f("source_message_id", "Source message ID", "text", false),
            ])
          }
        >
          Add observation
        </button>
      </div>
      <div className="notes-list">
        {e.notes
          .filter((n) =>
            JSON.stringify(n).toLowerCase().includes(query.toLowerCase()),
          )
          .map((n) => (
            <article key={n.id}>
              <header>
                <div>
                  <p className="eyebrow">
                    {controlLink(n)} · {str(n.recorded_at ?? n.simulated_at)}
                  </p>
                  <h2>{str(n.title ?? n.subject ?? n.id)}</h2>
                </div>
                <Badge>
                  {human(n.classification ?? n.claim_type ?? "proposed_note")}
                </Badge>
              </header>
              <p>{str(n.text ?? n.content)}</p>
              <NoteProvenance note={n} engagement={e} />
              {!n.text && Array.isArray(n.bullets) && (
                <ul>
                  {n.bullets.map((b, i) => (
                    <li key={i}>{str(b)}</li>
                  ))}
                </ul>
              )}
              {Array.isArray(n.history) && n.history.length > 0 && (
                <details>
                  <summary>Prior note versions and corrections</summary>
                  {(n.history as Row[]).map((prior, index) => (
                    <article key={index}>
                      <p>{str(prior.text ?? prior.content)}</p>
                      <small>
                        {str(prior.rationale)} · {str(prior.recorded_at)} ·{" "}
                        {str(prior.actor)}
                      </small>
                    </article>
                  ))}
                </details>
              )}
              <footer>
                <span>
                  Transcript reference:{" "}
                  {str(
                    n.source_message_id ??
                      n.source_message_ids ??
                      (Array.isArray(n.source_refs)
                        ? (n.source_refs as Row[]).map((ref) => ref.message_id)
                        : undefined),
                  )}
                </span>
                <button
                  onClick={() =>
                    onEdit(
                      "Correct note",
                      "note.correct",
                      [
                        f("text", "Corrected text", "textarea"),
                        f("rationale", "Reason for correction", "textarea"),
                      ],
                      {
                        note_id: n.id,
                        text: n.text ?? n.content,
                      },
                    )
                  }
                >
                  Correct with history
                </button>
              </footer>
            </article>
          ))}
      </div>
      {!e.notes.length && (
        <Empty title="Meeting notes will collect here">
          Each generated note retains its speaker and transcript references. You
          can add observations without changing company facts.
        </Empty>
      )}
    </>
  );
}
