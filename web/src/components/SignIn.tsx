import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useCatalog } from "../context/CatalogContext";
import { useData } from "../context/DataContext";
import { Icon } from "./Icon";

/** Any "Sign in" button opens the one dialog mounted in the app shell. */
export const OPEN_SIGNIN_EVENT = "mobius:open-signin";

export function openSignIn() {
  window.dispatchEvent(new Event(OPEN_SIGNIN_EVENT));
}

/** Opens the sign-in dialog. Its accessible name differs from the dialog's own "Sign in" submit button. */
export function SignInButton({ className = "btn btn-primary btn-sm", tip }: { className?: string; tip?: string }) {
  return (
    <button type="button" className={className} aria-label="Open sign-in" data-tip={tip} onClick={openSignIn}>
      <Icon name="lock" />
      <span>Sign in</span>
    </button>
  );
}

/** Shown in place of a page's data when the only thing missing is a sign-in. */
export function SignInPrompt() {
  return (
    <div className="state" role="status">
      <Icon name="lock" />
      <h3>Sign in to continue</h3>
      <p style={{ maxWidth: "52ch" }}>
        The vehicles and calculations are draft research data, open to the MOBIUS team. Ask the team for an access code.
      </p>
      <SignInButton />
    </div>
  );
}

/**
 * Team sign-in for the draft research datasets. The access code goes to the API once; the server
 * answers with an HttpOnly session cookie, and the code is cleared from memory after sign-in.
 */
export function SignInDialog() {
  const { internalConfigured, internalAuthorized } = useData();
  const { authorizeInternal } = useCatalog();
  const ref = useRef<HTMLDialogElement>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const open = () => {
      const d = ref.current;
      if (!d || d.open) return;
      setError(null);
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
    };
    window.addEventListener(OPEN_SIGNIN_EVENT, open);
    return () => window.removeEventListener(OPEN_SIGNIN_EVENT, open);
  }, []);

  const close = useCallback(() => {
    const d = ref.current;
    if (!d) return;
    if (typeof d.close === "function") d.close();
    else d.removeAttribute("open");
    setCode("");
    setError(null);
  }, []);

  useEffect(() => {
    if (internalAuthorized) close();
  }, [internalAuthorized, close]);

  if (!internalConfigured) return null;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!code.trim() || busy) return;
    setBusy(true);
    setError(null);
    const accepted = await authorizeInternal(code);
    setBusy(false);
    if (accepted) close();
    else setError("That access code was not accepted, or research sign-in is turned off on this server.");
  };

  return (
    <dialog ref={ref} className="signin" aria-labelledby="signin-title" onClose={() => { setCode(""); setError(null); }}>
      <form onSubmit={submit}>
        <div className="signin-head">
          <h2 id="signin-title">Sign in</h2>
          <button type="button" className="signin-x" aria-label="Close sign-in" onClick={close}>
            <Icon name="x" />
          </button>
        </div>
        <p className="signin-lede">For the MOBIUS team. Signing in shows the draft research datasets, including the Nexon pair.</p>
        <label htmlFor="signin-code">Access code</label>
        <input
          id="signin-code"
          className="input"
          type="password"
          autoComplete="off"
          autoFocus
          value={code}
          onChange={(e) => setCode(e.target.value)}
          aria-invalid={!!error}
          aria-describedby={error ? "signin-error signin-note" : "signin-note"}
        />
        {error && <span id="signin-error" className="field-error" role="alert">{error}</span>}
        <p id="signin-note" className="signin-note">
          The server issues an HttpOnly session cookie. The code is cleared after sign-in and never saved in the site bundle or browser storage.
        </p>
        <div className="signin-actions">
          <button type="button" className="btn btn-glass btn-sm" onClick={close}>Cancel</button>
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !code.trim()}>{busy ? "Checking…" : "Sign in"}</button>
        </div>
      </form>
    </dialog>
  );
}
