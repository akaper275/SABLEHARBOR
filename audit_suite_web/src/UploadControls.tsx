import type { RefObject } from "react";
import { str, type Row } from "./api";

export function UploadControls({
  kind,
  setKind,
  link,
  setLink,
  requests,
  inputRef,
  busy,
  onFile,
}: {
  kind: string;
  setKind: (s: string) => void;
  link: string;
  setLink: (s: string) => void;
  requests: Row[];
  inputRef: RefObject<HTMLInputElement | null>;
  busy: boolean;
  onFile: (file: File) => Promise<void>;
}) {
  return (
    <section className="upload-bar">
      <label>
        File purpose
        <select
          value={kind}
          onChange={(e) => {
            setKind(e.target.value);
            setLink("");
          }}
        >
          <option value="workpaper">Learner workpaper</option>
          <option value="evidence">Supplied evidence for PBC</option>
        </select>
      </label>
      <label>
        Link to request (required for supplied evidence)
        <select
          disabled={kind === "workpaper"}
          value={link}
          onChange={(e) => setLink(e.target.value)}
        >
          <option value="">Engagement-level file</option>
          {requests.map((r) => (
            <option key={r.id} value={r.id}>
              {r.id} · {str(r.title)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Retain original file
        <input
          ref={inputRef}
          type="file"
          disabled={busy || (kind === "evidence" && !link)}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void onFile(file);
          }}
        />
      </label>
      <p>
        Native files remain unchanged. Active content is not executed;
        unsupported previews retain the original.
      </p>
    </section>
  );
}
