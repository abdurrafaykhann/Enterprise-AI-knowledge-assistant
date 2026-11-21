import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { sx } from "./scene/store";

gsap.registerPlugin(ScrollTrigger);

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Calls `cb(true/false)` when the element is mostly in view. */
export function useInView(ref: React.RefObject<HTMLElement | null>, cb: (inView: boolean) => void, threshold = 0.45) {
  const fn = useRef(cb);
  fn.current = cb;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => fn.current(e.isIntersecting), { threshold });
    io.observe(el);
    return () => io.disconnect();
  }, [ref, threshold]);
}

/** Paragraph whose words fill in as you scroll. */
export function FillText({ text, as: Tag = "p", className = "" }: { text: string; as?: "p" | "h2"; className?: string }) {
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (reducedMotion()) return;
    const el = ref.current!;
    const ctx = gsap.context(() => {
      gsap.fromTo(
        el.querySelectorAll(".cs-w"),
        { opacity: 0.14 },
        { opacity: 1, stagger: 0.12, ease: "none", scrollTrigger: { trigger: el, start: "top 82%", end: "bottom 48%", scrub: true } },
      );
    }, el);
    return () => ctx.revert();
  }, []);
  const Comp = Tag as "p";
  return (
    <Comp ref={ref as React.RefObject<HTMLParagraphElement>} className={className} aria-label={text}>
      {text.split(" ").map((w, i) => (
        <span key={i} className="cs-w" aria-hidden>
          {w}{" "}
        </span>
      ))}
    </Comp>
  );
}

function Chapter({ n, kicker, children }: { n: string; kicker: string; children: ReactNode }) {
  return (
    <section className="cs-ch" id={`ch-${n}`}>
      <div className="cs-sticky">
        <p className="cs-kicker">
          <span>{n}</span> {kicker}
        </p>
        {children}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- 01 ask */
export function ChapterAsk() {
  const [hot, setHot] = useState(5);
  const ref = useRef<HTMLDivElement>(null);
  useInView(ref, (v) => (sx.topic = v ? (hot === 5 ? 4 : 5) : -1));
  const pick = (id: number) => {
    setHot(id);
    sx.topic = id === 5 ? 4 : 5;
  };
  return (
    <Chapter n="01" kicker="Ask">
      <div className="cs-split" ref={ref}>
        <div className="cs-copy">
          <FillText as="h2" className="cs-h2" text="Ask in plain language. Get an answer that shows its work." />
          <p className="cs-p">Every claim carries a number. Hover one and the passage it came from lights up, here and across the archive behind this page.</p>
        </div>
        <div className="cs-glass cs-demo">
          <p className="cs-q">What are the late payment terms with Harbor Parts?</p>
          <div className="cs-a">
            <span className="cs-ok">Supported by documents</span>
            <p>
              Late payments now incur interest at <b>1.5 percent per month</b>{" "}
              <button className={`cs-chip ${hot === 5 ? "on" : ""}`} onMouseEnter={() => pick(5)} onFocus={() => pick(5)} onClick={() => pick(5)} aria-label="Show source 5" data-cursor>
                5
              </button>
              . The earlier agreement charged <b>1 percent</b>{" "}
              <button className={`cs-chip ${hot === 6 ? "on" : ""}`} onMouseEnter={() => pick(6)} onFocus={() => pick(6)} onClick={() => pick(6)} aria-label="Show source 6" data-cursor>
                6
              </button>
              , but the 2025 amendment replaces it.
            </p>
          </div>
          <div className={`cs-src ${hot === 5 ? "on" : ""}`}>
            <b>supplier_contract_2025.pdf</b>
            <small>Page 1 · version 1</small>
            <mark>Late payments incur interest at 1.5 percent per month on the overdue amount, accruing daily.</mark>
          </div>
          <div className={`cs-src ${hot === 6 ? "on" : ""}`}>
            <b>supplier_contract_2024.pdf</b>
            <small>Page 1 · superseded</small>
            <mark>Late payments incur interest at 1 percent per month. Replaced by the 2025 amendment.</mark>
          </div>
        </div>
      </div>
    </Chapter>
  );
}

/* ---------------------------------------------------------------- 02 gate */
const DOCS = ["remote_work_policy", "leave_policy", "expense_policy", "travel_policy", "supplier_contract_2025", "supplier_contract_2024", "salary_bands"];
const PEOPLE = [
  { name: "Ben", role: "Employee", sees: 4 },
  { name: "Chloe", role: "Employee, Legal", sees: 6 },
  { name: "Amira", role: "Administrator", sees: 7 },
];

export function ChapterGate() {
  const [who, setWho] = useState(2);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    sx.persona = who;
  }, [who]);
  useInView(ref, (v) => setWho(v ? (w) => (w === 2 ? 0 : w) : 2));
  const p = PEOPLE[who];
  return (
    <Chapter n="02" kicker="Permissions">
      <div className="cs-split cs-split--flip" ref={ref}>
        <div className="cs-copy">
          <FillText as="h2" className="cs-h2" text="Everyone gets their own library. The database enforces it." />
          <p className="cs-p">Access is filtered inside the query, with row-level security as a second lock. Switch person: the archive behind this page locks the same documents.</p>
        </div>
        <div className="cs-glass cs-demo">
          <div className="cs-seg" role="tablist" aria-label="Choose who is signed in">
            {PEOPLE.map((x, i) => (
              <button key={x.name} role="tab" aria-selected={who === i} className={who === i ? "on" : ""} onClick={() => setWho(i)} data-cursor>
                {x.name}
                <small>{x.role}</small>
              </button>
            ))}
          </div>
          <ul className="cs-vault">
            {DOCS.map((d, i) => {
              const open = i < p.sees;
              return (
                <li key={d} className={open ? "open" : "locked"}>
                  <span>{open ? "◦" : "▪"}</span>
                  {d}.pdf
                  <em>{open ? "Visible" : "No access"}</em>
                </li>
              );
            })}
          </ul>
          <p className="cs-count">
            <b>{p.sees}</b> of 7 documents visible to {p.name}
          </p>
        </div>
      </div>
    </Chapter>
  );
}

/* ---------------------------------------------------------------- 03 meaning */
const QUERIES = [
  { q: "work from home days", t: 0 },
  { q: "late payment interest", t: 4 },
  { q: "parental leave", t: 1 },
  { q: "hotel spending limit", t: 2 },
];
const TOPIC_NAMES = ["remote_work_policy", "leave_policy", "expense_policy", "travel_policy", "supplier_contract_2025", "supplier_contract_2024", "salary_bands"];

export function ChapterMeaning() {
  const [qi, setQi] = useState(1);
  const ref = useRef<HTMLDivElement>(null);
  useInView(ref, (v) => (sx.topic = v ? QUERIES[qi].t : -1));
  const choose = (i: number) => {
    setQi(i);
    sx.topic = QUERIES[i].t;
  };
  return (
    <Chapter n="03" kicker="Meaning">
      <div className="cs-split" ref={ref}>
        <div className="cs-copy">
          <FillText as="h2" className="cs-h2" text="Search by meaning, not by keyword." />
          <p className="cs-p">Passages become points in a space where similar ideas sit together. Pick a question and the nearest documents ignite.</p>
        </div>
        <div className="cs-glass cs-demo">
          <div className="cs-qchips" role="group" aria-label="Choose a question">
            {QUERIES.map((x, i) => (
              <button key={x.q} className={i === qi ? "on" : ""} onClick={() => choose(i)} data-cursor>
                {x.q}
              </button>
            ))}
          </div>
          <div className="cs-nearest">
            <small>Nearest passage</small>
            <b>{TOPIC_NAMES[QUERIES[qi].t]}.pdf</b>
            <div className="cs-bar">
              <i style={{ width: `${[91, 94, 88, 90][qi]}%` }} />
            </div>
            <small>similarity {[0.91, 0.94, 0.88, 0.9][qi]}</small>
          </div>
        </div>
      </div>
    </Chapter>
  );
}

/* ---------------------------------------------------------------- 04 agent */
const STEPS = [
  ["Search the library", "6 passages from 2 contracts"],
  ["Compare 2024 and 2025 terms", "Interest rose from 1% to 1.5% per month"],
  ["Draft a note to Harbor Parts", "Reminder with the new rate and cited clause"],
  ["Send the email", "Leaves the building, so an administrator must approve"],
];

export function ChapterAgent() {
  const [step, setStep] = useState(0);
  const [approved, setApproved] = useState(false);
  const [run, setRun] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  useInView(ref, (v) => {
    if (v) setRun((r) => (r === 0 ? 1 : r));
    else {
      sx.gate = 0;
    }
  });
  useEffect(() => {
    if (run === 0) return;
    setStep(0);
    setApproved(false);
    sx.gate = 0;
    if (reducedMotion()) {
      setStep(3);
      return;
    }
    const timers = [1, 2, 3].map((n) => window.setTimeout(() => setStep(n), n * 1100));
    return () => timers.forEach(clearTimeout);
  }, [run]);
  return (
    <Chapter n="04" kicker="Agent">
      <div className="cs-split cs-split--flip" ref={ref}>
        <div className="cs-copy">
          <FillText as="h2" className="cs-h2" text="An agent that does the work, then asks before it acts." />
          <p className="cs-p">It can search, compare and draft on its own. Anything that leaves the building waits at the gate until a person approves.</p>
        </div>
        <div className="cs-glass cs-demo">
          <ol className="cs-steps">
            {STEPS.map(([t, d], i) => {
              const gated = i === 3;
              const state = i < step ? "done" : i === step ? (gated ? (approved ? "done" : "wait") : "run") : "todo";
              return (
                <li key={t} className={state}>
                  <span aria-hidden>{state === "done" ? "✓" : state === "wait" ? "!" : ""}</span>
                  <div>
                    <b>{t}</b>
                    <small>{state === "wait" ? "Paused at the gate: waiting for approval" : d}</small>
                  </div>
                </li>
              );
            })}
          </ol>
          <div className="cs-actions">
            <button
              className="cs-btn"
              disabled={step < 3 || approved}
              onClick={() => {
                setApproved(true);
                sx.gate = 1;
              }}
              data-cursor
              data-magnetic
            >
              {approved ? "Approved (simulation)" : "Approve"}
            </button>
            <button className="cs-link" onClick={() => setRun((r) => r + 1)} data-cursor>
              Replay
            </button>
          </div>
        </div>
      </div>
    </Chapter>
  );
}
