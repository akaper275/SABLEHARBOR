import { useEffect, useRef, useState } from "react";
import { request, requestAudio } from "./api";

function audioFilenameForMime(mimeType: string): string {
  const base = mimeType.split(";")[0].trim().toLowerCase();
  switch (base) {
    case "audio/ogg":
      return "recording.ogg";
    case "audio/mp4":
      return "recording.mp4";
    case "audio/wav":
    case "audio/x-wav":
      return "recording.wav";
    case "audio/mpeg":
      return "recording.mp3";
    default:
      return "recording.webm";
  }
}

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function VoiceInput({
  engagement,
  enabled,
  hasExistingDraft = false,
  onConfirm,
}: {
  engagement: string;
  enabled: boolean;
  hasExistingDraft?: boolean;
  onConfirm: (text: string, mode?: "append" | "replace") => void;
}) {
  const [recording, setRecording] = useState(false),
    [working, setWorking] = useState(false),
    [text, setText] = useState(""),
    [error, setError] = useState(""),
    [statusNotice, setStatusNotice] = useState(""),
    [elapsedSeconds, setElapsedSeconds] = useState(0),
    [micLevel, setMicLevel] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null),
    stream = useRef<MediaStream | null>(null),
    cancelled = useRef(false),
    mounted = useRef(true),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null),
    elapsedInterval = useRef<ReturnType<typeof setInterval> | null>(null),
    abortController = useRef<AbortController | null>(null),
    audioContext = useRef<AudioContext | null>(null),
    levelRaf = useRef<number | null>(null);

  function stopTimers() {
    if (timer.current) {
      clearTimeout(timer.current);
      timer.current = null;
    }
    if (elapsedInterval.current) {
      clearInterval(elapsedInterval.current);
      elapsedInterval.current = null;
    }
  }

  function stopAudioMeter() {
    if (levelRaf.current !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(levelRaf.current);
      levelRaf.current = null;
    }
    if (audioContext.current) {
      void audioContext.current.close().catch(() => undefined);
      audioContext.current = null;
    }
    if (mounted.current) setMicLevel(0);
  }

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      cancelled.current = true;
      abortController.current?.abort();
      recorder.current?.state === "recording" && recorder.current.stop();
      stream.current?.getTracks().forEach((t) => t.stop());
      stopTimers();
      if (levelRaf.current !== null && typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(levelRaf.current);
      }
      if (audioContext.current) {
        void audioContext.current.close().catch(() => undefined);
      }
    };
  }, []);
  const supported =
    typeof MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia;
  async function start() {
    setWorking(true);
    setError("");
    setStatusNotice("");
    setText("");
    setElapsedSeconds(0);
    setMicLevel(0);
    cancelled.current = false;
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        media.getTracks().forEach((t) => t.stop());
        return;
      }
      stream.current = media;
      try {
        const AudioCtx =
          typeof AudioContext !== "undefined"
            ? AudioContext
            : (
                window as unknown as {
                  webkitAudioContext?: typeof AudioContext;
                }
              ).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          audioContext.current = ctx;
          const source = ctx.createMediaStreamSource(media);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 256;
          source.connect(analyser);
          const data = new Uint8Array(analyser.fftSize);
          const sample = () => {
            if (!mounted.current || audioContext.current !== ctx) return;
            analyser.getByteTimeDomainData(data);
            let sum = 0;
            for (let i = 0; i < data.length; i++) {
              const centered = (data[i] - 128) / 128;
              sum += centered * centered;
            }
            const rms = Math.sqrt(sum / data.length);
            setMicLevel(Math.min(100, Math.round(rms * 250)));
            levelRaf.current = requestAnimationFrame(sample);
          };
          levelRaf.current = requestAnimationFrame(sample);
        }
      } catch {
        /* Headless or restricted environments may omit AudioContext. */
      }
      const type = [
        "audio/webm;codecs=opus",
        "audio/ogg;codecs=opus",
        "audio/mp4",
      ].find((t) => MediaRecorder.isTypeSupported(t));
      const r = new MediaRecorder(media, type ? { mimeType: type } : undefined);
      recorder.current = r;
      const chunks: BlobPart[] = [];
      r.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      r.onstop = async () => {
        media.getTracks().forEach((t) => t.stop());
        stopTimers();
        stopAudioMeter();
        if (!mounted.current) return;
        setRecording(false);
        if (cancelled.current) {
          setWorking(false);
          setStatusNotice("Recording discarded.");
          return;
        }
        setWorking(true);
        const controller = new AbortController();
        abortController.current = controller;
        try {
          const mime = r.mimeType || type || "audio/webm";
          const blob = new Blob(chunks, { type: mime });
          if (blob.size > 12000000)
            throw Error(
              "Recording exceeds the local speech limit. Try a shorter message.",
            );
          const form = new FormData();
          form.set("file", blob, audioFilenameForMime(mime));
          const result = await request<{ text: string }>(
            `/api/engagements/${encodeURIComponent(engagement)}/voice/transcribe`,
            "POST",
            form,
            { signal: controller.signal },
          );
          if (!result.text.trim())
            throw Error(
              "No speech was recognized. Check the microphone and try again.",
            );
          if (mounted.current) setText(result.text);
        } catch (e) {
          if (!mounted.current) return;
          if (e instanceof DOMException && e.name === "AbortError") {
            setStatusNotice("Transcription cancelled.");
          } else if (e instanceof Error && e.name === "AbortError") {
            setStatusNotice("Transcription cancelled.");
          } else {
            setError((e as Error).message);
          }
        } finally {
          if (abortController.current === controller) {
            abortController.current = null;
          }
          if (mounted.current) setWorking(false);
        }
      };
      r.start(1000);
      setRecording(true);
      setWorking(false);
      elapsedInterval.current = setInterval(() => {
        if (mounted.current) setElapsedSeconds((s) => s + 1);
      }, 1000);
      timer.current = setTimeout(
        () => r.state === "recording" && r.stop(),
        110000,
      );
    } catch (e) {
      stream.current?.getTracks().forEach((t) => t.stop());
      stopTimers();
      stopAudioMeter();
      setError((e as Error).message);
      setWorking(false);
    }
  }
  return (
    <section className="voice-input" aria-label="Local voice input">
      <div className="actions">
        <button
          type="button"
          disabled={!enabled || !supported || working}
          onClick={() => (recording ? recorder.current?.stop() : void start())}
        >
          {recording ? "Stop and transcribe" : "Record a voice draft"}
        </button>
        {recording && (
          <button
            type="button"
            onClick={() => {
              cancelled.current = true;
              recorder.current?.stop();
            }}
          >
            Discard recording
          </button>
        )}
        {working && !recording && (
          <button
            type="button"
            onClick={() => {
              abortController.current?.abort();
            }}
          >
            Cancel transcription
          </button>
        )}
        {recording && (
          <>
            <span className="recording-dot" aria-hidden="true" />
            <progress
              max={100}
              value={micLevel}
              aria-label="Microphone input level"
            />
          </>
        )}
        <span role="status">
          {recording
            ? `Recording ${formatDuration(elapsedSeconds)} / 1:50`
            : working
              ? "Transcribing locally…"
              : !enabled
                ? "Local speech runtime unavailable"
                : !supported
                  ? "Microphone capture is unavailable in this browser"
                  : statusNotice ||
                    "English transcription · stays on this local service"}
        </span>
      </div>
      {error && <p role="alert">{error}</p>}
      {text && (
        <div className="transcript">
          <label>
            Review and correct the transcript
            <textarea
              aria-label="Review and correct the transcript"
              rows={3}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </label>
          {hasExistingDraft ? (
            <>
              <p role="status">
                Your message draft already contains text. Append keeps your
                draft; Replace overwrites it.
              </p>
              <div className="actions">
                <button
                  type="button"
                  className="primary"
                  onClick={() => {
                    onConfirm(text, "append");
                    setText("");
                  }}
                >
                  Append to message draft
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onConfirm(text, "replace");
                    setText("");
                  }}
                >
                  Replace message draft
                </button>
              </div>
            </>
          ) : (
            <button
              type="button"
              onClick={() => {
                onConfirm(text, "append");
                setText("");
              }}
            >
              Use transcript in message draft
            </button>
          )}
          <small>
            Nothing is sent to the company until you send the message.
          </small>
        </div>
      )}
    </section>
  );
}
export function SpeakButton({
  engagement,
  message,
  enabled,
  textLength,
}: {
  engagement: string;
  message: string;
  enabled: boolean;
  textLength?: number;
}) {
  const [busy, setBusy] = useState(false),
    [url, setURL] = useState(""),
    [error, setError] = useState("");
  const tooLong =
    textLength !== undefined && (textLength === 0 || textLength > 1500);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  return (
    <div className="speech-output">
      <button
        type="button"
        disabled={!enabled || busy || tooLong}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            const blob = await requestAudio(
              `/api/engagements/${encodeURIComponent(engagement)}/voice/synthesize`,
              { message_id: message },
            );
            setURL(URL.createObjectURL(blob));
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Preparing local audio…" : "Read aloud"}
      </button>
      {textLength !== undefined && textLength > 1500 && (
        <small>
          Too long for local speech ({textLength.toLocaleString()} / 1,500 chars
          max).
        </small>
      )}
      {url && (
        <audio
          controls
          src={url}
          aria-label="Synthetic reading of company message"
        />
      )}
      {url && <small>Synthetic voice · original message retained above</small>}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
