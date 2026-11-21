import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { api, auth, Me, Persona, setCsrf } from "./api";
import Admin from "./pages/Admin";
import Agent from "./pages/Agent";
import Ask from "./pages/Ask";
import Home from "./pages/Home";
import Library from "./pages/Library";
import Login from "./pages/Login";

const Landing = lazy(() => import("./landing/Landing"));
const Cinema = lazy(() => import("./cinema/Cinema"));

const toPersona = (me: Me): Persona => ({
  id: me.user.id,
  name: me.user.name,
  email: me.user.email,
  role: me.role,
  org: me.org.name,
});

export type Session = { persona: Persona; logout: () => void; llmMode: string };

export default function App() {
  const [persona, setPersona] = useState<Persona | null>(null);
  const [ready, setReady] = useState(false);
  const [llmMode, setLlmMode] = useState("live");
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const health = await api.health();
        setLlmMode(health.llm_mode);
        setDemo(!!health.demo_readonly);
        const me = await auth.session();
        if (me) {
          setCsrf(me.csrf_token);
          setPersona(toPersona(me));
        }
      } catch {
        // not signed in
      }
      setReady(true);
    })();
  }, []);

  if (!ready) return <div className="boot">Loading…</div>;
  if (!persona)
    return (
      <Routes>
        <Route
          path="/"
          element={
            <Suspense fallback={<div className="boot">Loading…</div>}>
              <Cinema />
            </Suspense>
          }
        />
        <Route
          path="/draft"
          element={
            <Suspense fallback={<div className="boot">Loading…</div>}>
              <Landing />
            </Suspense>
          }
        />
        <Route
          path="/signin"
          element={
            <Login
              onSignedIn={(me) => {
                setCsrf(me.csrf_token);
                setPersona(toPersona(me));
              }}
            />
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    );
  const session: Session = {
    persona,
    llmMode,
    logout: () => {
      auth.logout().finally(() => {
        setCsrf("");
        setPersona(null);
      });
    },
  };
  return (
    <>
      {demo && <div className="demo-pill" role="note">Public demo · read-only</div>}
      <Routes>
      <Route path="/ask/:conversationId?" element={<Ask session={session} />} />
      <Route path="/library" element={<Library session={session} />} />
      <Route path="/agent" element={<Agent session={session} />} />
      <Route path="/admin" element={<Admin session={session} />} />
      <Route path="/" element={<Home session={session} />} />
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
