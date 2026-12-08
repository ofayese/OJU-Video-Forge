import { type FormEvent, useState } from "react";
import { LayersIcon } from "../components";

const errorText = (error: unknown) => (error instanceof Error ? error.message : "Request failed.");

export function LoginScreen({ error, onAuthenticate }: {
  error: string;
  onAuthenticate: (username: string, password: string, register: boolean) => Promise<void>;
}) {
  const [register, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [passwordVisible, setPasswordVisible] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const password = String(data.get("password") ?? "");
    form.reset();
    setBusy(true);
    setFormError("");
    try {
      await onAuthenticate(String(data.get("username") ?? ""), password, register);
    } catch (reason) {
      setFormError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  return <main className="ovf-login">
    <section className="ovf-login-card" aria-labelledby="login-heading">
      <div className="ovf-login-head">
        <span className="ovf-brand-mark" aria-hidden="true"><LayersIcon size={20} /></span>
        <div>
          <h1 id="login-heading">OJU Video Forge</h1>
          <p>{register ? "Create a local account, then sign in." : "Sign in to your private production workspace."}</p>
        </div>
      </div>
      {(formError || error) && <p role="alert" className="ovf-notice ovf-notice-danger">{formError || error}</p>}
      <form onSubmit={submit}>
        <label className="ovf-label" htmlFor="username">Username</label>
        <input id="username" className="ovf-input" name="username" autoComplete="off" minLength={3} maxLength={64} required disabled={busy} />
        <label className="ovf-label" htmlFor="password">Password <span className="ovf-meta">(12–128 characters)</span></label>
        <div className="ovf-input-wrap">
          <input id="password" className="ovf-input has-end" name="password" type={passwordVisible ? "text" : "password"}
            autoComplete="off" minLength={12} maxLength={128} required disabled={busy} />
          <button type="button" className="ovf-icon-button ovf-icon-button-sm" style={{ position: "absolute", right: 4 }}
            aria-label={passwordVisible ? "Hide password" : "Show password"} onClick={() => setPasswordVisible((value) => !value)}>
            {passwordVisible ? "◑" : "◐"}
          </button>
        </div>
        <button type="submit" className="ovf-button ovf-button-primary ovf-button-lg is-full" disabled={busy}>
          {busy ? "Please wait…" : register ? "Create account and sign in" : "Sign in"}
        </button>
        <button type="button" className="ovf-button ovf-button-ghost ovf-button-md is-full" disabled={busy}
          onClick={() => { setRegister(!register); setFormError(""); }}>
          {register ? "Use an existing account" : "Create account"}
        </button>
      </form>
      <p className="ovf-fineprint">Bearer session in memory only. Signing out or reloading clears it. Everything runs on this machine.</p>
    </section>
  </main>;
}
