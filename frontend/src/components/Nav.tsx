import { NavLink } from "react-router-dom";
import type { Session } from "../App";

export default function Nav({ session }: { session: Session }) {
  return (
    <nav className="mainnav" aria-label="Main">
      <NavLink to="/" end>Home</NavLink>
      <NavLink to="/ask">Ask</NavLink>
      <NavLink to="/library">Library</NavLink>
      <NavLink to="/agent">Agent</NavLink>
      {session.persona.role === "admin" && <NavLink to="/admin">Admin</NavLink>}
    </nav>
  );
}
