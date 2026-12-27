import { human, str, type Engagement, type Row } from "./api";

export function NoteProvenance({
  note,
  engagement,
}: {
  note: Row;
  engagement: Engagement;
}) {
  const showRefs = (refs: unknown) =>
    Array.isArray(refs)
      ? refs.map((ref: Row, index: number) => {
          const message = engagement.meetings
            .flatMap((meeting) =>
              Array.isArray(meeting.messages)
                ? (meeting.messages as Row[])
                : [],
            )
            .find((m) => m.id === ref.message_id);
          const role =
            ref.speaker_role ??
            (message?.role === "user"
              ? "LEARNER"
              : message?.role === "assistant"
                ? "COMPANY"
                : "UNRESOLVED");
          const speaker =
            ref.speaker_id ?? message?.person_id ?? message?.actor;
          const person = engagement.people.find((p) => p.id === speaker);
          return (
            <li key={index}>
              <strong>
                {human(role)} speaker: {str(person?.name ?? speaker)}
              </strong>
              <p>
                Message: {str(ref.message_id)} · Span: {str(ref.start)}–
                {str(ref.end)}
              </p>
              <blockquote>
                {str(
                  ref.original_text ??
                    message?.content ??
                    "Original message not available in this view",
                )}
              </blockquote>
            </li>
          );
        })
      : null;
  return (
    <details>
      <summary>Sources and speakers</summary>
      <p>
        Extracted notes remain unconfirmed statements. Source attribution does
        not establish that a control operated.
      </p>
      <ul>{showRefs(note.source_refs)}</ul>
      {Array.isArray(note.attributed_bullets) &&
        (note.attributed_bullets as Row[]).map((bullet, index) => (
          <section key={index}>
            <h3>Extracted statement {index + 1}</h3>
            <p>{str(bullet.text)}</p>
            <small>{human(bullet.classification)}</small>
            <ul>{showRefs(bullet.source_refs)}</ul>
          </section>
        ))}
    </details>
  );
}
