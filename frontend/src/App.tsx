import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { api, getUser, Persona, setUser } from "./api";
import Agent from "./pages/Agent";
import Ask from "./pages/Ask";
import Library from "./pages/Library";
import Login from "./pages/Login";

export type Session = { persona: Persona; logout: () => void; llmMode: string };

export default function App() {
  const [persona, setPersona] = useState<Persona | null>(null);
  const [ready, setReady] = useState(false);
  const [llmMode, setLlmMode] = useState("live");

  useEffect(() => {
    (async () => {
      try {
        setLlmMode((await api.health()).llm_mode);
        const id = getUser();
        if (id) {
          const found = (await api.personas()).find((p) => p.id === id);
          if (found) setPersona(found);
          else setUser(null);
        }
      } catch {
        setUser(null);
      }
      setReady(true);
    })();
  }, []);

  if (!ready) return <div className="boot">Loading…</div>;
  if (!persona)
    return (
      <Login
        onPick={(p) => {
          setUser(p.id);
          setPersona(p);
        }}
      />
    );
  const session: Session = {
    persona,
    llmMode,
    logout: () => {
      setUser(null);
      setPersona(null);
    },
  };
  return (
    <Routes>
      <Route path="/ask/:conversationId?" element={<Ask session={session} />} />
      <Route path="/library" element={<Library session={session} />} />
      <Route path="/agent" element={<Agent session={session} />} />
      <Route path="*" element={<Navigate to="/ask" replace />} />
    </Routes>
  );
}
