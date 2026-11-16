import { useEffect, useState } from "react";
import { api, Persona } from "../api";

// Development persona picker. Replaced by real email/password login in Phase 8.
export default function Login({ onPick }: { onPick: (p: Persona) => void }) {
  const [people, setPeople] = useState<Persona[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.personas().then(setPeople).catch(() => setError("Could not reach the API. Is the backend running?"));
  }, []);

  return (
    <main className="login">
      <div className="login-card">
        <div className="brand-mark">Atlas</div>
        <h1>Your company’s knowledge, with sources.</h1>
        <p className="muted">
          Choose a demo persona. What you can find depends on your role and the documents you are
          allowed to read.
        </p>
        {error && <p className="callout danger">{error}</p>}
        <ul className="personas">
          {people?.map((p) => (
            <li key={p.id}>
              <button onClick={() => onPick(p)}>
                <span className="avatar">{p.name[0]}</span>
                <span>
                  <strong>{p.name}</strong>
                  <small>
                    {p.role === "admin" ? "Administrator" : "Employee"} · {p.org}
                  </small>
                </span>
              </button>
            </li>
          ))}
        </ul>
        <p className="fineprint">
          Demo data is synthetic. Sign-in here is a development shortcut, not authentication.
        </p>
      </div>
    </main>
  );
}
