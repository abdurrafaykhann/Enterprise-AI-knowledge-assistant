import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import answerShot from "./assets/answer.webp";
import "./landing.css";
import Poster from "./Poster";
import type { Quality } from "./scene/Figure";
import { AgentFlow, CitedAnswer, Gate, SemanticCloud } from "./sections/Story";

const Scene = lazy(() => import("./scene/Scene"));
gsap.registerPlugin(ScrollTrigger);

function detect() {
  const params = new URLSearchParams(location.search);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let webgl = false;
  try {
    webgl = !!document.createElement("canvas").getContext("webgl2");
  } catch {
    webgl = false;
  }
  const small = innerWidth < 760 || matchMedia("(pointer: coarse)").matches;
  const weak = (navigator.hardwareConcurrency ?? 8) <= 4;
  let quality: Quality = small ? "low" : weak ? "mid" : "high";
  const forced = params.get("q");
  if (forced === "low" || forced === "mid" || forced === "high") quality = forced;
  const scene = params.get("scene") !== "0" && webgl && !reduced;
  return { reduced, webgl, quality, scene };
}

const HEADLINE = ["Ask", "your", "company", "anything.", "Get", "answers", "you", "can", "verify."];

export default function Landing() {
  const caps = useMemo(detect, []);
  const root = useRef<HTMLDivElement>(null);
  const scroll = useRef(0);
  const [ready, setReady] = useState(!caps.scene);

  useEffect(() => {
    const el = root.current!;
    const lenis = caps.reduced ? null : new Lenis({ lerp: 0.1, wheelMultiplier: 0.9 });
    let tick: ((t: number) => void) | null = null;
    if (lenis) {
      lenis.on("scroll", ScrollTrigger.update);
      tick = (t) => lenis.raf(t * 1000);
      gsap.ticker.add(tick);
      gsap.ticker.lagSmoothing(0);
    }

    const ctx = gsap.context(() => {
      if (!caps.reduced) {
        const tl = gsap.timeline({ defaults: { ease: "power3.out" } });
        tl.from(".l-nav", { y: -18, opacity: 0, duration: 0.9 })
          .fromTo(".hw", { opacity: 0, y: 28, filter: "blur(16px)" }, { opacity: 1, y: 0, filter: "blur(0px)", duration: 1.2, stagger: 0.085 }, 0.1)
          .fromTo(".l-sub, .l-cta", { opacity: 0, y: 18, filter: "blur(8px)" }, { opacity: 1, y: 0, filter: "blur(0px)", duration: 1, stagger: 0.12 }, "-=0.55")
          .fromTo(".l-window", { y: 150, opacity: 0 }, { y: 0, opacity: 1, duration: 1.5, ease: "power4.out" }, 0.35);

        gsap.to(".l-window", {
          yPercent: -9,
          ease: "none",
          scrollTrigger: { trigger: ".l-hero", start: "top top", end: "bottom top", scrub: true },
        });
        ScrollTrigger.create({
          trigger: ".l-hero",
          start: "top top",
          end: "bottom top",
          onUpdate: (self) => (scroll.current = self.progress),
        });
        gsap.utils.toArray<HTMLElement>(".l-reveal").forEach((node) => {
          gsap.fromTo(
            node,
            { opacity: 0, y: 40, filter: "blur(10px)" },
            { opacity: 1, y: 0, filter: "blur(0px)", duration: 1, ease: "power3.out", scrollTrigger: { trigger: node, start: "top 85%" } },
          );
        });
      }
    }, el);

    return () => {
      ctx.revert();
      ScrollTrigger.getAll().forEach((t) => t.kill());
      if (tick) gsap.ticker.remove(tick);
      lenis?.destroy();
    };
  }, [caps.reduced]);

  return (
    <div className="landing" ref={root} id="top">
      <header className="l-nav">
        <Link to="/" className="l-logo" aria-label="Atlas home">
          <span className="mark" aria-hidden />
          Atlas
        </Link>
        <nav aria-label="Primary">
          <a href="#how">How it works</a>
          <a href="#craft">Under the hood</a>
        </nav>
        <Link to="/signin" className="l-pill l-pill--ghost">
          Sign in
        </Link>
      </header>

      <section className="l-hero" aria-label="Introduction">
        <div className={`l-poster ${caps.scene && ready ? "is-hidden" : ""}`} aria-hidden>
          <Poster />
        </div>
        {caps.scene && (
          <div className="l-canvas" aria-hidden>
            <Suspense fallback={null}>
              <Scene scroll={scroll} initialQuality={caps.quality} onReady={() => setReady(true)} />
            </Suspense>
          </div>
        )}

        <div className="l-copy">
          <h1 aria-label="Ask your company anything. Get answers you can verify.">
            {HEADLINE.map((w, i) => (
              <span key={i} className="hword" aria-hidden>
                <span className="hw">{w}</span>
              </span>
            ))}
          </h1>
          <p className="l-sub">
            Atlas reads your documents, cites every claim, and shows each person only what they are allowed to see.
          </p>
          <div className="l-cta">
            <Link to="/signin" className="l-pill">
              Try the live demo
            </Link>
            <a href="#how" className="l-link">
              See how it works <span aria-hidden>↓</span>
            </a>
          </div>
        </div>

        <figure className="l-window" aria-label="Atlas answering a question with cited sources">
          <div className="bar" aria-hidden>
            <i />
            <i />
            <i />
            <span>Atlas · Northwind Freight</span>
          </div>
          <img src={answerShot} alt="Atlas answering a question with a supported label, citations and a source preview" width={1280} height={809} />
        </figure>
      </section>

      <section className="l-section" id="how">
        <p className="l-eyebrow l-reveal">How it works</p>
        <h2 className="l-reveal">Every answer has a source. Every source has a gate.</h2>

        <div className="l-chapter l-reveal">
          <div className="l-chapter-copy">
            <span className="l-num">01</span>
            <h3>Cited, or it says so</h3>
            <p>Claims point at the exact page. If the documents do not say, Atlas answers “not found” instead of guessing.</p>
          </div>
          <CitedAnswer />
        </div>

        <div className="l-chapter l-reveal">
          <div className="l-chapter-copy">
            <span className="l-num">02</span>
            <h3>Only what you may see</h3>
            <p>Permissions are enforced inside the database query, with row-level security as a second lock. Switch person and watch the library change.</p>
          </div>
          <Gate />
        </div>

        <div className="l-chapter l-reveal">
          <div className="l-chapter-copy">
            <span className="l-num">03</span>
            <h3>Search by meaning</h3>
            <p>Passages are embedded and ranked by similarity, then re-checked against permissions. No keyword matching required.</p>
          </div>
          <SemanticCloud />
        </div>

        <div className="l-chapter l-reveal">
          <div className="l-chapter-copy">
            <span className="l-num">04</span>
            <h3>An agent that asks first</h3>
            <p>It can search, compare and draft. Anything that leaves the building waits for an administrator.</p>
          </div>
          <AgentFlow />
        </div>
      </section>

      <section className="l-section l-section--dark" id="craft">
        <p className="l-eyebrow l-reveal">Under the hood</p>
        <h2 className="l-reveal">Built end to end, and tested like it matters.</h2>
        <ul className="l-stats l-reveal">
          <li><b>195</b><span>backend tests</span></li>
          <li><b>9</b><span>real-browser tests</span></li>
          <li><b>0.94</b><span>recall@1 on the benchmark</span></li>
          <li><b>RLS</b><span>enforced in Postgres</span></li>
        </ul>
        <ul className="l-stack l-reveal" aria-label="Technology">
          {["FastAPI", "Postgres + pgvector", "Row-level security", "React 19", "three.js", "GSAP", "Playwright"].map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <h2 className="l-reveal l-close">See it answer something real.</h2>
        <div className="l-cta l-reveal">
          <Link to="/signin" className="l-pill l-pill--light">Open the live demo</Link>
          <a href="#top" className="l-link l-link--light" onClick={(e) => { e.preventDefault(); scrollTo({ top: 0, behavior: "smooth" }); }}>Back to top ↑</a>
        </div>
        <footer className="l-foot">
          <span>Atlas · Northwind Freight demo data</span>
          <span>Public demo is read-only. No real documents.</span>
        </footer>
      </section>
    </div>
  );
}
