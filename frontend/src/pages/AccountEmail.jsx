// Pages reached from account emails, plus the "forgot password" request.
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { verifyEmail, forgotPassword, resetPassword } from "../utils/api";
import "../styles/theme.css";
import "../styles/auth.css";

const tokenFrom = (hash) => new URLSearchParams(hash.slice(1)).get("token") || "";

// One card with a single submit button: a click (not page load) spends the link,
// so mail scanners and React's double effects cannot use it up.
function ActionCard({ title, button, action, children }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const { data } = await action();
      setDone(data.message);
    } catch (err) {
      setError(err.response?.data?.message || err.message || "Something went wrong.");
    } finally { setBusy(false); }
  };

  return (
    <div className="auth-root">
      <div className="auth-right">
        <div className="auth-card">
          <div className="auth-form-head"><h2>{title}</h2></div>
          {done ? <p>{done}</p> : (
            <form className="auth-form" onSubmit={submit}>
              {children}
              {error && <div className="auth-err">{error}</div>}
              <button type="submit" className="auth-submit-btn" disabled={busy}>
                {busy ? <span className="spinner" /> : button}
              </button>
            </form>
          )}
          <p><Link to="/auth">Back to sign in</Link></p>
        </div>
      </div>
    </div>
  );
}

export function VerifyEmail() {
  const token = tokenFrom(useLocation().hash);
  return <ActionCard title="Verify your email" button="Verify email" action={() => verifyEmail(token)} />;
}

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  return (
    <ActionCard title="Forgot password" button="Send reset link" action={() => forgotPassword(email)}>
      <div className="auth-field">
        <label>Email</label>
        <input className="auth-input no-ico" type="email" value={email}
          onChange={e => setEmail(e.target.value)} autoComplete="email" required />
      </div>
    </ActionCard>
  );
}

export function ResetPassword() {
  const token = tokenFrom(useLocation().hash);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const action = () => password === confirm
    ? resetPassword(token, password)
    : Promise.reject(new Error("Passwords do not match."));
  return (
    <ActionCard title="Set a new password" button="Update password" action={action}>
      <div className="auth-field">
        <label>New password</label>
        <input className="auth-input no-ico" type="password" value={password} minLength={8}
          onChange={e => setPassword(e.target.value)} autoComplete="new-password" required />
      </div>
      <div className="auth-field">
        <label>Confirm password</label>
        <input className="auth-input no-ico" type="password" value={confirm}
          onChange={e => setConfirm(e.target.value)} autoComplete="new-password" required />
      </div>
    </ActionCard>
  );
}
