import { useEffect, useState, type MutableRefObject } from "react";
import { human, str, type Bootstrap, type Engagement, type Row } from "./api";
import type { BackgroundJob, submitMeetingJob } from "./backgroundWork";
import {
  sameConsultation,
  validConsultation,
  type Consultation,
} from "./companyConsultation";
import { Badge, Empty } from "./components";
import { ConsultationProvenance } from "./ConsultationProvenance";
import { ConversationProvenance } from "./ConversationProvenance";
import { MeetingConsultation } from "./MeetingConsultation";
import { MeetingSourceContext } from "./MeetingSourceContext";
import { samePins, type SourcePin } from "./meetingSources";
import { SpeakButton, VoiceInput } from "./Voice";
import type { DetailContext, Section } from "./workspaceHelpers";

export type PendingSendRecord = {
  engagement: string;
  sourceContext: string;
  command: Parameters<typeof submitMeetingJob>[1];
};

export function MeetingWorkspace({
  engagement: e,
  bootstrap,
  section,
  activeMeeting,
  message,
  busy,
  bgJobs,
  submittedMeetingJobs,
  selectedSources,
  selectedConsultation,
  sourceSelectionKey,
  sourceContext,
  pendingSend,
  onSelectMeeting,
  onMessageChange,
  onVoiceConfirm,
  onSourcesChange,
  onConsultationChange,
  onSubmitMessage,
  onRestorePending,
  onClearPending,
  onDetail,
  onRun,
}: {
  engagement: Engagement;
  bootstrap: Bootstrap;
  section: Section;
  activeMeeting: Row | undefined;
  message: string;
  busy: boolean;
  bgJobs: BackgroundJob[];
  submittedMeetingJobs: Record<string, string>;
  selectedSources: SourcePin[];
  selectedConsultation: Consultation | null;
  sourceSelectionKey: string;
  sourceContext: string;
  pendingSend: MutableRefObject<PendingSendRecord | null>;
  onSelectMeeting: (id: string) => void;
  onMessageChange: (value: string) => void;
  onVoiceConfirm: (text: string, mode?: "append" | "replace") => void;
  onSourcesChange: (pins: SourcePin[]) => void;
  onConsultationChange: (value: Consultation | null) => void;
  onSubmitMessage: () => Promise<void>;
  onRestorePending: () => void;
  onClearPending: () => void;
  onDetail: (next: DetailContext) => void;
  onRun: (kind: string, payload: Record<string, unknown>) => void;
}) {
  const [sendingSync, setSendingSync] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  useEffect(() => {
    if (!sendingSync) {
      setElapsedSeconds(0);
      return;
    }
    const timer = setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [sendingSync]);

  const ownerLink = (row: Row) => {
    const id = str(
      row.owner_id ??
        row.person_id ??
        (Array.isArray(row.owner_ids) ? row.owner_ids[0] : undefined),
    );
    const person = e.people.find((p) => p.id === id);
    return person ? (
      <button
        className="text-link"
        onClick={() => onDetail({ row: person, kind: "person" })}
      >
        {str(person.name)}
      </button>
    ) : (
      str(row.owner ?? row.owner_id ?? row.person_id ?? row.owner_ids)
    );
  };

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

  const messages = Array.isArray(activeMeeting?.messages)
    ? (activeMeeting.messages as Row[])
    : [];

  const awaitingBgReply = Boolean(
    activeMeeting &&
    bgJobs.some(
      (job) =>
        (job.kind === "meeting.message" || !job.kind) &&
        (job.status === "PENDING" || job.status === "RUNNING") &&
        submittedMeetingJobs[job.id] === activeMeeting.id,
    ),
  );

  const awaitingReply = awaitingBgReply || sendingSync;

  return (
    <div className="meeting-layout">
      <aside>
        <h3>Meeting record</h3>
        {e.meetings.map((m) => (
          <button
            key={m.id}
            className={activeMeeting?.id === m.id ? "current" : ""}
            onClick={() => onSelectMeeting(m.id)}
          >
            <strong>{str(m.title ?? m.subject ?? m.id)}</strong>
            <small>
              {human(m.status)} · {str(m.simulated_at ?? m.scheduled_at)}
            </small>
          </button>
        ))}
      </aside>
      <section className="conversation">
        <header>
          <p className="eyebrow">
            {section === "kickoff"
              ? "Engagement kickoff"
              : "Control-owner conversation"}
          </p>
          <h2>
            {str(
              activeMeeting?.title ??
                activeMeeting?.subject ??
                "Open the meeting",
            )}
          </h2>
          {activeMeeting && (
            <p>
              {ownerLink(activeMeeting)} · {controlLink(activeMeeting)}
            </p>
          )}
        </header>
        <div className="messages" role="log" aria-live="polite">
          {messages.length ? (
            messages.map((m, i) => {
              const rawContent = m.content ?? m.text;
              const rawLength =
                typeof rawContent === "string" ? rawContent.length : 0;
              return (
                <article
                  key={m.id ?? i}
                  className={
                    ["learner", "user"].includes(String(m.role))
                      ? "learner"
                      : ""
                  }
                >
                  <div>
                    <strong>
                      {str(m.speaker_name ?? m.speaker ?? m.role)}
                    </strong>
                    <Badge>{human(m.claim_type ?? "statement")}</Badge>
                  </div>
                  <p>{str(m.content ?? m.text)}</p>
                  <ConversationProvenance
                    engagement={e}
                    message={m}
                    onPreview={(kind, row) => onDetail({ kind, row })}
                  />
                  <ConsultationProvenance
                    engagement={e}
                    message={m}
                    onPreview={(kind, row, ref) => {
                      if (ref)
                        onDetail({
                          kind,
                          row,
                          focusMessage: {
                            meeting_id: row.id,
                            message_id: String(ref.message_id),
                            sha256: String(ref.sha256),
                          },
                          savedAtRevision: e.revision,
                        });
                    }}
                  />
                  {m.role === "assistant" && (
                    <SpeakButton
                      engagement={e.id}
                      message={m.id}
                      enabled={!!e.capabilities.voice}
                      textLength={rawLength}
                    />
                  )}
                  {!!m.source_message_id && (
                    <small>Source: {str(m.source_message_id)}</small>
                  )}
                </article>
              );
            })
          ) : (
            <Empty title="The conversation is ready when you are">
              Messages, requests and resulting notes will be retained here.
            </Empty>
          )}
          {awaitingReply && (
            <article
              className="awaiting-reply"
              role="status"
              aria-live="polite"
            >
              <strong>Company reply</strong>
              <p>Awaiting company reply…</p>
              {sendingSync && !bootstrap.capabilities.background_jobs && (
                <>
                  <progress aria-label="Awaiting company reply" />
                  <small>{elapsedSeconds}s elapsed</small>
                </>
              )}
            </article>
          )}
        </div>
        {activeMeeting ? (
          <form
            className="message-form"
            onSubmit={async (event) => {
              event.preventDefault();
              setSendingSync(true);
              try {
                await onSubmitMessage();
              } finally {
                setSendingSync(false);
              }
            }}
          >
            <label>
              Ask the owner
              <textarea
                aria-label="Ask the owner"
                required
                rows={3}
                value={message}
                onChange={(event) => onMessageChange(event.target.value)}
                placeholder="Ask about the process, changes, population or supporting records…"
              />
            </label>
            {bootstrap.capabilities.company_message_sources &&
              Boolean(activeMeeting.person_id) && (
                <MeetingSourceContext
                  key={sourceSelectionKey}
                  engagement={e}
                  personId={str(activeMeeting.person_id)}
                  pins={selectedSources}
                  onChange={onSourcesChange}
                />
              )}
            {bootstrap.capabilities.company_consultations &&
              Boolean(activeMeeting.person_id) && (
                <MeetingConsultation
                  key={sourceSelectionKey}
                  engagement={e}
                  viewerId={bootstrap.viewer.id}
                  targetMeetingId={activeMeeting.id}
                  value={selectedConsultation}
                  onChange={onConsultationChange}
                  disabled={busy}
                />
              )}
            <VoiceInput
              engagement={e.id}
              enabled={!!e.capabilities.voice}
              hasExistingDraft={Boolean(message.trim())}
              onConfirm={onVoiceConfirm}
            />
            <div>
              {pendingSend.current && !busy && (
                <p>
                  A send is unconfirmed. Check background work before composing
                  a replacement.
                  <button type="button" onClick={onRestorePending}>
                    Restore unconfirmed question
                  </button>
                  <button type="button" onClick={onClearPending}>
                    Clear local retry after inspection
                  </button>
                </p>
              )}
              <span className="hint">
                Statements remain attributed. A conversation does not complete a
                test.
              </span>
              <button className="primary" disabled={busy || !message.trim()}>
                Send message
              </button>
            </div>
          </form>
        ) : (
          <button
            className="primary"
            disabled={busy || !["READY", "KICKOFF", "ACTIVE"].includes(e.phase)}
            onClick={() => onRun("kickoff.start", {})}
          >
            Begin kickoff meeting
          </button>
        )}
      </section>
    </div>
  );
}

export { sameConsultation, samePins, validConsultation };
