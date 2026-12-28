import { useState } from "react";
import { request } from "./api";

export function Login({ onSuccess }: { onSuccess: () => void }) {
  const [credential, setCredential] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <main className="login">
      <img
        src="/brand/sable-harbor__primary-horizontal.svg"
        alt="Sable Harbor"
      />
      <h1>Audit workspace sign-in</h1>
      <p>Sign in with the local access credential provided by your operator.</p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            await request("/api/session", "POST", { credential });
            setCredential("");
            onSuccess();
          } catch (error) {
            setError((error as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Access credential
          <input
            type="password"
            autoComplete="current-password"
            value={credential}
            onChange={(e) => setCredential(e.target.value)}
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          {busy ? "Signing in…" : "Enter workroom"}
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </form>
      <small>
        Private training environment · No real client communications
      </small>
    </main>
  );
}
