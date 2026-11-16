import { useEffect, useState } from "react";
import { admin, ApiError, Member } from "../api";

/** Share a collection or a single document. Administrators always have access to everything. */
export default function AccessDialog({
  kind,
  id,
  title,
  onClose,
}: {
  kind: "collections" | "documents";
  id: string;
  title: string;
  onClose: () => void;
}) {
  const [members, setMembers] = useState<Member[]>([]);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [everyone, setEveryone] = useState(false);
  const [restricted, setRestricted] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    Promise.all([admin.members(), admin.access(kind, id)])
      .then(([m, a]) => {
        setMembers(m.filter((x) => x.role !== "admin"));
        setEveryone(a.grants.some((g) => g.principal_type === "org"));
        setChosen(new Set(a.grants.filter((g) => g.principal_type === "user").map((g) => g.principal_id)));
        setRestricted(!!a.restricted);
      })
      .catch(() => setError("Could not load sharing settings."));
  }, [kind, id]);

  async function save() {
    setError("");
    const grants: { principal_type: "user" | "org"; principal_id?: string }[] = [];
    if (everyone) grants.push({ principal_type: "org" });
    chosen.forEach((u) => grants.push({ principal_type: "user", principal_id: u }));
    try {
      await admin.setAccess(kind, id, grants, kind === "documents" ? restricted : undefined);
      setSaved(true);
      setTimeout(onClose, 600);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save.");
    }
  }

  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label={`Sharing for ${title}`}>
      <form onSubmit={(e) => { e.preventDefault(); save(); }}>
        <h2>Who can read “{title}”?</h2>
        <p className="muted small">Administrators can always read everything in the organization.</p>
        {kind === "documents" && (
          <label className="check">
            <input type="checkbox" checked={restricted} onChange={(e) => setRestricted(e.target.checked)} />
            Restricted: ignore the collection’s sharing and use only the people below
          </label>
        )}
        <div className="access-list">
          <label className="check">
            <input type="checkbox" checked={everyone} onChange={(e) => setEveryone(e.target.checked)} />
            Everyone in the organization
          </label>
          {members.map((m) => (
            <label key={m.id} className="check">
              <input
                type="checkbox"
                checked={chosen.has(m.id)}
                onChange={(e) =>
                  setChosen((p) => {
                    const n = new Set(p);
                    if (e.target.checked) n.add(m.id);
                    else n.delete(m.id);
                    return n;
                  })
                }
              />
              {m.name} <small className="muted">{m.email}</small>
            </label>
          ))}
          {members.length === 0 && <p className="muted small">No employees yet.</p>}
        </div>
        {error && <p className="callout danger" role="alert">{error}</p>}
        <div className="row-actions">
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary" type="submit">{saved ? "Saved" : "Save"}</button>
        </div>
      </form>
    </div>
  );
}
