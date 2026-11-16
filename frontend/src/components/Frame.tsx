import { ReactNode, useState } from "react";
import type { Session } from "../App";
import Nav from "./Nav";

/** Page chrome for Library and Agent (Ask has its own sidebar with conversations). */
export default function Frame({ session, title, children }: { session: Session; title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="shell">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand">
          <span className="brand-mark">Atlas</span>
          <small>{session.persona.org}</small>
        </div>
        <Nav session={session} />
        <div style={{ flex: 1 }} />
        <footer className="who">
          <span className="avatar">{session.persona.name[0]}</span>
          <span>
            <strong>{session.persona.name}</strong>
            <small>{session.persona.role === "admin" ? "Administrator" : "Employee"}</small>
          </span>
          <button className="ghost" onClick={session.logout}>
            Switch
          </button>
        </footer>
      </aside>
      <main className="page">
        <header className="topbar">
          <button className="icon menu" aria-label="Open menu" onClick={() => setOpen((o) => !o)}>
            ☰
          </button>
          <h1>{title}</h1>
        </header>
        {children}
      </main>
    </div>
  );
}
