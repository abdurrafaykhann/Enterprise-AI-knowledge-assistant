import { FormEvent, useState } from "react";
import { ApiError, auth, Me } from "../api";

const DEMO = import.meta.env.VITE_DEMO_HINT !== "false";
const DEMO_ACCOUNTS = [
  { name: "Amira Hassan", role: "Administrator", email: "amira@northwind.example" },
  { name: "Ben Carter", role: "Employee", email: "ben@northwind.example" },
  { name: "Chloe Diaz", role: "Employee, Legal", email: "chloe@northwind.example" },
];

export default function Login({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSignedIn(await auth.login(email, password));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <div className="login-card">
        <div className="brand-mark">Atlas</div>
        <h1>Your company’s knowledge, with sources.</h1>
        <p className="muted">Sign in to ask questions about the documents you are allowed to read.</p>
        <form onSubmit={submit} className="loginform">
          <label>
            Email
            <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Password
            <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          {error && <p className="callout danger" role="alert">{error}</p>}
          <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
        {DEMO && (
          <>
            <p className="fineprint">Demo workspace (synthetic data). Password for all demo accounts: <code>demo-password</code></p>
            <ul className="personas">
              {DEMO_ACCOUNTS.map((a) => (
                <li key={a.email}>
                  <button type="button" onClick={() => { setEmail(a.email); setPassword("demo-password"); }}>
                    <span className="avatar">{a.name[0]}</span>
                    <span><strong>{a.name}</strong><small>{a.role}</small></span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </main>
  );
}
