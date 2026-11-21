import { useEffect, useMemo, useRef, useState } from "react";

/* ------------------------------------------------------------------ 1. cited answers */

const SOURCES = [
  {
    id: 5,
    file: "supplier_contract_2025.pdf",
    page: "Page 1 · version 1",
    text: "Late payments incur interest at 1.5 percent per month on the overdue amount, accruing daily until paid in full.",
  },
  {
    id: 6,
    file: "supplier_contract_2024.pdf",
    page: "Page 1 · superseded",
    text: "Late payments incur interest at 1 percent per month. This clause is replaced by the 2025 amendment.",
  },
];

export function CitedAnswer() {
  const [hot, setHot] = useState<number | null>(5);
  const chip = (id: number) => (
    <button
      type="button"
      className={`chip ${hot === id ? "is-hot" : ""}`}
      onMouseEnter={() => setHot(id)}
      onFocus={() => setHot(id)}
      onClick={() => setHot(id)}
      aria-label={`Show source ${id}`}
    >
      {id}
    </button>
  );
  return (
    <div className="demo demo-cite">
      <div className="demo-col">
        <p className="demo-q">What are the late payment terms with Harbor Parts?</p>
        <div className="demo-answer">
          <span className="badge-ok">Supported by documents</span>
          <p>
            Late payments now incur interest at <b>1.5 percent per month</b> {chip(5)}. The earlier agreement charged <b>1 percent</b> {chip(6)}, but the 2025
            amendment replaces it.
          </p>
        </div>
        <p className="demo-hint">Hover a number to light up the passage it came from.</p>
      </div>
      <div className="demo-col demo-sources">
        {SOURCES.map((s) => (
          <article key={s.id} className={`src ${hot === s.id ? "is-hot" : ""}`}>
            <header>
              <span className="chip static">{s.id}</span>
              <div>
                <b>{s.file}</b>
                <small>{s.page}</small>
              </div>
            </header>
            <p>
              <mark>{s.text}</mark>
            </p>
          </article>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 2. who can see what */

const DOCS = [
  { f: "remote_work_policy.pdf", t: "Policy" },
  { f: "leave_policy.pdf", t: "Policy" },
  { f: "expense_policy.pdf", t: "Policy" },
  { f: "travel_policy.pdf", t: "Policy" },
  { f: "supplier_contract_2025.pdf", t: "Contract" },
  { f: "supplier_contract_2024.pdf", t: "Contract" },
  { f: "salary_bands.pdf", t: "Restricted" },
];
const PERSONAS = [
  { name: "Ben", role: "Employee", sees: [0, 1, 2, 3] },
  { name: "Chloe", role: "Employee, Legal", sees: [0, 1, 2, 3, 4, 5] },
  { name: "Amira", role: "Administrator", sees: [0, 1, 2, 3, 4, 5, 6] },
];

export function Gate() {
  const [who, setWho] = useState(0);
  const p = PERSONAS[who];
  const answer =
    who === 0
      ? { ok: false, text: "I could not find this in the documents you can access." }
      : { ok: true, text: "Late payments incur interest at 1.5 percent per month. [supplier_contract_2025.pdf, p.1]" };
  return (
    <div className="demo demo-gate">
      <div className="demo-col">
        <div className="seg" role="tablist" aria-label="Choose who is signed in">
          {PERSONAS.map((x, i) => (
            <button key={x.name} role="tab" aria-selected={who === i} className={who === i ? "on" : ""} onClick={() => setWho(i)}>
              {x.name}
              <small>{x.role}</small>
            </button>
          ))}
        </div>
        <p className="demo-q">What are the late payment terms with Harbor Parts?</p>
        <div className={`demo-answer ${answer.ok ? "" : "is-no"}`} aria-live="polite">
          <span className={answer.ok ? "badge-ok" : "badge-no"}>{answer.ok ? "Supported by documents" : "Not found"}</span>
          <p>{answer.text}</p>
        </div>
        <p className="demo-hint">Same question, different person. The database filters before the model ever sees a passage.</p>
      </div>
      <div className="demo-col">
        <ul className="vault">
          {DOCS.map((d, i) => {
            const open = p.sees.includes(i);
            return (
              <li key={d.f} className={open ? "open" : "locked"} style={{ transitionDelay: `${i * 35}ms` }}>
                <span className="lock" aria-hidden>
                  {open ? "◦" : "⌑"}
                </span>
                <span className="fn">{d.f}</span>
                <span className="tag">{open ? d.t : "No access"}</span>
              </li>
            );
          })}
        </ul>
        <p className="demo-count">
          <b>{p.sees.length}</b> of {DOCS.length} documents visible to {p.name}
        </p>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 3. semantic search */

const TOPICS = [
  { f: "remote_work_policy", c: [0.18, 0.3] },
  { f: "leave_policy", c: [0.1, 0.68] },
  { f: "expense_policy", c: [0.38, 0.82] },
  { f: "travel_policy", c: [0.5, 0.5] },
  { f: "supplier_contract_2025", c: [0.82, 0.28] },
  { f: "supplier_contract_2024", c: [0.9, 0.62] },
  { f: "salary_bands", c: [0.62, 0.15] },
];
const QUERIES = [
  { q: "work from home days", topic: 0 },
  { q: "late payment interest", topic: 4 },
  { q: "how much parental leave", topic: 1 },
  { q: "hotel spending limit", topic: 2 },
];

interface Dot {
  hx: number;
  hy: number;
  x: number;
  y: number;
  topic: number;
  r: number;
}

export function SemanticCloud() {
  const ref = useRef<HTMLCanvasElement>(null);
  const [qi, setQi] = useState(1);
  const qiRef = useRef(qi);
  qiRef.current = qi;

  const dots = useMemo<Dot[]>(() => {
    const out: Dot[] = [];
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    TOPICS.forEach((t, topic) => {
      for (let i = 0; i < 34; i++) {
        const a = rnd() * Math.PI * 2;
        const d = Math.pow(rnd(), 0.7) * 0.085;
        const x = t.c[0] + Math.cos(a) * d * 1.25;
        const y = t.c[1] + Math.sin(a) * d;
        out.push({ hx: x, hy: y, x, y, topic, r: 1.6 + rnd() * 1.6 });
      }
    });
    return out;
  }, []);

  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let visible = false;
    let w = 0;
    let h = 0;
    const resize = () => {
      const r = cv.getBoundingClientRect();
      const dpr = Math.min(devicePixelRatio || 1, 2);
      w = r.width;
      h = r.height;
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(cv);

    const mouse = { x: -1, y: -1 };
    const move = (e: PointerEvent) => {
      const r = cv.getBoundingClientRect();
      mouse.x = (e.clientX - r.left) / r.width;
      mouse.y = (e.clientY - r.top) / r.height;
    };
    const leave = () => (mouse.x = mouse.y = -1);
    cv.addEventListener("pointermove", move);
    cv.addEventListener("pointerleave", leave);

    const frame = (ms: number) => {
      const t = ms / 1000;
      const target = TOPICS[QUERIES[qiRef.current].topic].c;
      ctx.clearRect(0, 0, w, h);
      // query pin
      const qx = 0.5 + (target[0] - 0.5) * 0.25;
      const qy = 0.5 + (target[1] - 0.5) * 0.25;
      for (const d of dots) {
        const hit = d.topic === QUERIES[qiRef.current].topic;
        const tx = hit ? d.hx + (qx - d.hx) * 0.22 : d.hx;
        const ty = hit ? d.hy + (qy - d.hy) * 0.22 : d.hy;
        const wob = reduced ? 0 : 0.004;
        let gx = tx + Math.sin(t * 0.7 + d.hx * 20) * wob;
        let gy = ty + Math.cos(t * 0.6 + d.hy * 20) * wob;
        if (mouse.x >= 0) {
          const dx = gx - mouse.x;
          const dy = gy - mouse.y;
          const dd = Math.hypot(dx * 1.6, dy);
          if (dd < 0.12) {
            const f = (0.12 - dd) / 0.12;
            gx += dx * f * 0.25;
            gy += dy * f * 0.25;
          }
        }
        d.x += (gx - d.x) * 0.09;
        d.y += (gy - d.y) * 0.09;
        const px = d.x * w;
        const py = d.y * h;
        ctx.beginPath();
        ctx.arc(px, py, hit ? d.r * 1.35 : d.r, 0, Math.PI * 2);
        ctx.fillStyle = hit ? "rgba(255,140,50,0.95)" : "rgba(30,40,80,0.28)";
        ctx.fill();
        if (hit) {
          ctx.beginPath();
          ctx.arc(px, py, d.r * 3.2, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(255,140,50,0.12)";
          ctx.fill();
        }
      }
      // labels
      ctx.font = "500 11px Inter, system-ui, sans-serif";
      TOPICS.forEach((tp, i) => {
        const on = i === QUERIES[qiRef.current].topic;
        ctx.fillStyle = on ? "#c2570f" : "rgba(30,40,80,0.5)";
        ctx.textAlign = "center";
        ctx.fillText(tp.f.replace("supplier_", "") + ".pdf", Math.min(Math.max(tp.c[0] * w, 62), w - 62), tp.c[1] * h + 0.13 * h);
      });
      // query pin
      ctx.beginPath();
      ctx.arc(qx * w, qy * h, 5, 0, Math.PI * 2);
      ctx.fillStyle = "#12141a";
      ctx.fill();
      ctx.strokeStyle = "rgba(18,20,26,0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(qx * w, qy * h, 5 + 5 + Math.sin(t * 2.2) * 2, 0, Math.PI * 2);
      ctx.stroke();
      if (visible && !reduced) raf = requestAnimationFrame(frame);
    };
    const io = new IntersectionObserver(
      ([e]) => {
        visible = e.isIntersecting;
        cancelAnimationFrame(raf);
        if (visible) raf = requestAnimationFrame(frame);
      },
      { threshold: 0.05 },
    );
    io.observe(cv);
    if (reduced) {
      frame(0);
      const redraw = () => frame(0);
      window.addEventListener("resize", redraw);
    }
    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      ro.disconnect();
      cv.removeEventListener("pointermove", move);
      cv.removeEventListener("pointerleave", leave);
    };
  }, [dots]);

  // in reduced-motion mode there is no loop, so redraw when the query changes
  useEffect(() => {
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const cv = ref.current;
    cv?.dispatchEvent(new Event("pointerleave"));
  }, [qi]);

  return (
    <div className="demo demo-cloud">
      <div className="demo-col demo-cloud-ctl">
        <p className="demo-hint">Every passage becomes a point in meaning-space. Pick a question and watch the closest ones answer.</p>
        <div className="qchips" role="group" aria-label="Choose a question">
          {QUERIES.map((q, i) => (
            <button key={q.q} className={i === qi ? "on" : ""} onClick={() => setQi(i)}>
              {q.q}
            </button>
          ))}
        </div>
        <p className="demo-count">
          Nearest: <b>{TOPICS[QUERIES[qi].topic].f}.pdf</b>
        </p>
      </div>
      <div className="demo-col cloud-wrap">
        <canvas ref={ref} className="cloud" role="img" aria-label="Scatter plot of document passages grouped by topic, with the closest cluster highlighted" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 4. agent that asks first */

const STEPS = [
  { label: "Search the library", detail: "6 passages from 2 contracts" },
  { label: "Compare 2024 and 2025 terms", detail: "Interest rose from 1% to 1.5% per month" },
  { label: "Draft a note to Harbor Parts", detail: "Reminder with the new rate and cited clause" },
  { label: "Send the email", detail: "Leaves the building, so it needs an administrator", gated: true },
];

export function AgentFlow() {
  const [step, setStep] = useState(0);
  const [approved, setApproved] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const [run, setRun] = useState(0);

  useEffect(() => {
    const el = ref.current!;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setRun((r) => (r === 0 ? 1 : r)), { threshold: 0.4 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (run === 0) return;
    setStep(0);
    setApproved(false);
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setStep(3);
      return;
    }
    const timers = [1, 2, 3].map((n) => window.setTimeout(() => setStep(n), n * 1100));
    return () => timers.forEach(clearTimeout);
  }, [run]);

  return (
    <div className="demo demo-agent" ref={ref}>
      <ol className="steps">
        {STEPS.map((s, i) => {
          const state = i < step ? "done" : i === step ? (s.gated ? (approved ? "done" : "wait") : "run") : "todo";
          return (
            <li key={s.label} className={`step ${state}`}>
              <span className="dot" aria-hidden>
                {state === "done" ? "✓" : state === "wait" ? "⌑" : ""}
              </span>
              <div>
                <b>{s.label}</b>
                <small>{state === "wait" ? "Paused: waiting for approval" : s.detail}</small>
              </div>
            </li>
          );
        })}
      </ol>
      <div className="agent-card">
        <p className="eyebrow-s">Approval needed</p>
        <h4>Send “Updated late payment terms” to Harbor Parts?</h4>
        <p>
          The agent can read and compare on its own. Anything that sends data out is held until a person with the right role says yes.
        </p>
        <div className="agent-actions">
          <button className="l-pill" disabled={step < 3 || approved} onClick={() => setApproved(true)}>
            {approved ? "Approved (simulation)" : "Approve"}
          </button>
          <button className="l-link" onClick={() => setRun((r) => r + 1)}>
            Replay
          </button>
        </div>
      </div>
    </div>
  );
}
