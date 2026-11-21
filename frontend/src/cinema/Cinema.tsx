import gsap from "gsap";
import { Draggable } from "gsap/Draggable";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChapterAgent, ChapterAsk, ChapterGate, ChapterMeaning } from "./Chapters";
import "./cinema.css";
import { sx } from "./scene/store";
import type { Quality } from "./scene/Experience";

import answerShot from "../landing/assets/answer.webp";
import analyticsShot from "../landing/assets/analytics.webp";
import libraryShot from "../landing/assets/library.webp";
import overviewShot from "../landing/assets/overview.webp";
import notFoundShot from "../landing/assets/notfound.webp";

const Experience = lazy(() => import("./scene/Experience"));
gsap.registerPlugin(ScrollTrigger, Draggable);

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
  const q = params.get("q");
  if (q === "low" || q === "mid" || q === "high") quality = q;
  const scene = params.get("scene") !== "0" && webgl && !reduced;
  return { reduced, webgl, quality, scene, touch: matchMedia("(pointer: coarse)").matches };
}

const LINES = [["Know", "what"], ["your", "company"], ["knows."]];

const SHOTS = [
  { src: answerShot, t: "Cited answers", d: "Every claim points at a page." },
  { src: overviewShot, t: "Command centre", d: "What was asked, what was supported." },
  { src: libraryShot, t: "Library", d: "Collections, versions, who can read what." },
  { src: analyticsShot, t: "Analytics", d: "Quality and cost, measured." },
  { src: notFoundShot, t: "Honest “not found”", d: "No evidence, no invention." },
];

const STATS = [
  { to: 195, label: "backend tests", dec: 0 },
  { to: 9, label: "real-browser tests", dec: 0 },
  { to: 0.94, label: "recall@1 on the benchmark", dec: 2 },
  { to: 3, label: "people, 3 different libraries", dec: 0 },
];

export default function Cinema() {
  const caps = useMemo(detect, []);
  const root = useRef<HTMLDivElement>(null);
  const [sceneReady, setSceneReady] = useState(!caps.scene);
  const [done, setDone] = useState(false);
  const counter = useRef<HTMLSpanElement>(null);
  const pre = useRef<HTMLDivElement>(null);
  const readyRef = useRef(sceneReady);
  readyRef.current = sceneReady;

  // ---- preloader -> liquid curtain reveal -> hero entrance --------------------------------
  useEffect(() => {
    const el = root.current!;
    document.documentElement.classList.add("cs-lock");
    const obj = { v: 0 };
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      const tl = gsap.timeline({
        onComplete: () => {
          setDone(true);
          document.documentElement.classList.remove("cs-lock");
        },
      });
      tl.to(obj, { v: 100, duration: 0.5, ease: "power2.out", onUpdate: () => counter.current && (counter.current.textContent = String(Math.round(obj.v)).padStart(3, "0")) })
        .to(".cs-pre-in", { yPercent: -30, opacity: 0, duration: 0.6, ease: "expo.in" }, "+=0.1")
        .fromTo(pre.current, { clipPath: "ellipse(140% 140% at 50% 0%)" }, { clipPath: "ellipse(140% 0% at 50% 0%)", duration: 1.3, ease: "expo.inOut" }, "-=0.2")
        .fromTo(".cs-ch-in", { yPercent: 115 }, { yPercent: 0, duration: 1.4, ease: "expo.out", stagger: 0.035 }, "-=0.55")
        .fromTo(".cs-hero-fade", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 1.1, ease: "expo.out", stagger: 0.12 }, "-=1.0")
        .fromTo(".cs-nav", { y: -30, opacity: 0 }, { y: 0, opacity: 1, duration: 1, ease: "expo.out" }, "-=1.0");
    };
    const ctx = gsap.context(() => {
      gsap.to(obj, {
        v: 88,
        duration: 2.2,
        ease: "power1.out",
        onUpdate: () => counter.current && (counter.current.textContent = String(Math.round(obj.v)).padStart(3, "0")),
        onComplete: () => {
          const wait = () => (readyRef.current ? finish() : setTimeout(wait, 120));
          wait();
        },
      });
    }, el);
    const safety = setTimeout(finish, 9000); // never trap the visitor behind the loader
    return () => {
      clearTimeout(safety);
      ctx.revert();
      document.documentElement.classList.remove("cs-lock");
    };
  }, []);

  // ---- smooth scroll, scroll-linked scene, reveals -----------------------------------------
  useEffect(() => {
    const el = root.current!;
    const lenis = caps.reduced ? null : new Lenis({ lerp: 0.085, wheelMultiplier: 0.95 });
    let tick: ((t: number) => void) | null = null;
    const nav = el.querySelector<HTMLElement>(".cs-nav");
    if (lenis) {
      lenis.on("scroll", ScrollTrigger.update);
      lenis.on("scroll", (e: { direction: number; scroll: number }) => {
        if (!nav) return;
        nav.classList.toggle("is-hidden", e.direction === 1 && e.scroll > 160);
      });
      tick = (t) => lenis.raf(t * 1000);
      gsap.ticker.add(tick);
      gsap.ticker.lagSmoothing(0);
    }
    // anchor links go through Lenis so the camera flight stays smooth
    const onAnchor = (e: Event) => {
      const a = (e.target as HTMLElement).closest<HTMLAnchorElement>('a[href^="#"]');
      if (!a) return;
      const target = el.querySelector<HTMLElement>(a.getAttribute("href")!);
      if (!target) return;
      e.preventDefault();
      if (lenis) lenis.scrollTo(target, { duration: 2.2 });
      else target.scrollIntoView();
    };
    el.addEventListener("click", onAnchor);

    const ctx = gsap.context(() => {
      ScrollTrigger.create({ trigger: el, start: "top top", end: "bottom bottom", onUpdate: (self) => (sx.p = self.progress) });
      if (caps.reduced) return;

      // velocity -> skew on headline blocks and scene aberration
      const skews = gsap.utils.toArray<HTMLElement>(".cs-skew");
      const setSkews = skews.map((n) => gsap.quickSetter(n, "skewY", "deg"));
      let vSm = 0;
      const onTick = () => {
        const v = lenis ? Math.max(-1, Math.min(1, lenis.velocity / 40)) : 0;
        vSm += (v - vSm) * 0.12;
        sx.v = vSm;
        setSkews.forEach((s) => s(vSm * 3.5));
      };
      gsap.ticker.add(onTick);

      // hero fades as the camera leaves it
      gsap.to(".cs-hero-copy", { opacity: 0, y: -80, ease: "none", scrollTrigger: { trigger: ".cs-hero", start: "top top", end: "bottom 30%", scrub: true } });

      // showcase: pinned horizontal gallery on desktop
      const mm = gsap.matchMedia();
      mm.add("(min-width: 861px)", () => {
        const track = el.querySelector<HTMLElement>(".cs-track")!;
        const dist = () => track.scrollWidth - innerWidth + innerWidth * 0.12;
        gsap.to(track, {
          x: () => -dist(),
          ease: "none",
          scrollTrigger: { trigger: ".cs-hz", start: "top top", end: () => "+=" + dist(), pin: true, scrub: 1, invalidateOnRefresh: true },
        });
        gsap.utils.toArray<HTMLElement>(".cs-shot img").forEach((img) => {
          gsap.fromTo(img, { scale: 1.25 }, { scale: 1, ease: "none", scrollTrigger: { trigger: ".cs-hz", start: "top top", end: () => "+=" + dist(), scrub: true } });
        });
      });

      // stats count up when they arrive
      gsap.utils.toArray<HTMLElement>(".cs-num").forEach((n) => {
        const to = parseFloat(n.dataset.to!);
        const dec = parseInt(n.dataset.dec!, 10);
        const o = { v: 0 };
        gsap.to(o, { v: to, duration: 2.2, ease: "expo.out", scrollTrigger: { trigger: n, start: "top 88%", once: true }, onUpdate: () => (n.textContent = o.v.toFixed(dec)) });
      });

      // generic reveals
      gsap.utils.toArray<HTMLElement>(".cs-reveal").forEach((n) => {
        gsap.fromTo(n, { opacity: 0, y: 50, filter: "blur(10px)" }, { opacity: 1, y: 0, filter: "blur(0px)", duration: 1.2, ease: "expo.out", scrollTrigger: { trigger: n, start: "top 86%" } });
      });
      // closing headline: clip wipe
      gsap.fromTo(".cs-close-line", { yPercent: 110 }, { yPercent: 0, duration: 1.3, ease: "expo.out", stagger: 0.12, scrollTrigger: { trigger: ".cs-cta", start: "top 65%" } });

      // draggable glass chip
      const chip = el.querySelector<HTMLElement>(".cs-drag");
      if (chip) Draggable.create(chip, { bounds: ".cs-cta-panel", inertia: false, edgeResistance: 0.8, type: "x,y", cursor: "grab", activeCursor: "grabbing" });

      return () => gsap.ticker.remove(onTick);
    }, el);

    // ---- pointer: scene parallax, fluid, cursor, magnetic buttons, hero char warp ------------
    const dot = el.querySelector<HTMLElement>(".cs-cursor-dot");
    const ring = el.querySelector<HTMLElement>(".cs-cursor-ring");
    const dx = dot ? gsap.quickTo(dot, "x", { duration: 0.12 }) : null;
    const dy = dot ? gsap.quickTo(dot, "y", { duration: 0.12 }) : null;
    const rx = ring ? gsap.quickTo(ring, "x", { duration: 0.45, ease: "power3" }) : null;
    const ry = ring ? gsap.quickTo(ring, "y", { duration: 0.45, ease: "power3" }) : null;
    const chars = Array.from(el.querySelectorAll<HTMLElement>(".cs-char"));
    const charState = chars.map(() => ({ y: 0, s: 0 }));
    let raf = 0;
    const onMove = (e: PointerEvent) => {
      sx.px = (e.clientX / innerWidth) * 2 - 1;
      sx.py = -((e.clientY / innerHeight) * 2 - 1);
      sx.mx = e.clientX / innerWidth;
      sx.my = 1 - e.clientY / innerHeight;
      dx?.(e.clientX);
      dy?.(e.clientY);
      rx?.(e.clientX);
      ry?.(e.clientY);
      const over = (e.target as HTMLElement).closest("[data-cursor], a, button");
      ring?.classList.toggle("is-big", !!over);
      // magnetic buttons
      el.querySelectorAll<HTMLElement>("[data-magnetic]").forEach((b) => {
        const r = b.getBoundingClientRect();
        const cx = r.left + r.width / 2;
        const cy = r.top + r.height / 2;
        const d = Math.hypot(e.clientX - cx, e.clientY - cy);
        const pull = d < 110 ? 0.3 : 0;
        gsap.to(b, { x: (e.clientX - cx) * pull, y: (e.clientY - cy) * pull, duration: 0.5, ease: "power3.out" });
      });
    };
    window.addEventListener("pointermove", onMove);
    const warp = () => {
      const px = sx.mx * innerWidth;
      const py = (1 - sx.my) * innerHeight;
      for (let i = 0; i < chars.length; i++) {
        const r = chars[i].getBoundingClientRect();
        if (r.bottom < 0 || r.top > innerHeight) continue;
        const d = Math.hypot(px - (r.left + r.width / 2), py - (r.top + r.height / 2));
        const f = Math.max(0, 1 - d / 220);
        const st = charState[i];
        st.y += (-f * 26 - st.y) * 0.12;
        st.s += (f - st.s) * 0.12;
        chars[i].style.transform = `translateY(${st.y.toFixed(1)}px) skewX(${(-st.s * 14).toFixed(1)}deg) scaleY(${(1 + st.s * 0.18).toFixed(3)})`;
      }
      raf = requestAnimationFrame(warp);
    };
    if (!caps.reduced && !caps.touch) raf = requestAnimationFrame(warp);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", onMove);
      el.removeEventListener("click", onAnchor);
      ctx.revert();
      ScrollTrigger.getAll().forEach((t) => t.kill());
      if (tick) gsap.ticker.remove(tick);
      lenis?.destroy();
      sx.p = 0;
      sx.topic = -1;
      sx.gate = 0;
      sx.persona = 2;
    };
  }, [caps]);

  return (
    <div className={`cs ${done || caps.reduced ? "is-live" : ""} ${caps.scene ? "" : "no-gl"}`} ref={root} id="top">
      {!caps.touch && (
        <>
          <div className="cs-cursor-dot" aria-hidden />
          <div className="cs-cursor-ring" aria-hidden />
        </>
      )}

      {!caps.reduced && !done && (
        <div className="cs-pre" ref={pre} data-liquid-ignore aria-hidden>
          <div className="cs-pre-in">
            <span className="cs-pre-brand">Atlas</span>
            <span className="cs-pre-count" ref={counter}>000</span>
            <span className="cs-pre-sub">Indexing the archive</span>
          </div>
        </div>
      )}

      {caps.scene && (
        <div className="cs-canvas" aria-hidden>
          <Suspense fallback={null}>
            <Experience quality={caps.quality} onReady={() => setSceneReady(true)} />
          </Suspense>
        </div>
      )}
      <div className="cs-vignette" aria-hidden />

      <header className="cs-nav cs-glass">
        <Link to="/" className="cs-logo" data-cursor aria-label="Atlas home">
          <i aria-hidden /> Atlas
        </Link>
        <nav aria-label="Primary">
          <a href="#ch-01" data-cursor>Product</a>
          <a href="#showcase" data-cursor>Inside</a>
          <a href="#proof" data-cursor>Proof</a>
        </nav>
        <Link to="/signin" className="cs-nav-cta" data-cursor>
          Sign in
        </Link>
      </header>

      <main className="cs-main">
        <section className="cs-hero" aria-label="Introduction">
          <div className="cs-hero-copy cs-skew">
            <p className="cs-eyebrow cs-hero-fade">Atlas · Enterprise knowledge assistant</p>
            <h1 aria-label="Know what your company knows.">
              {LINES.map((line, li) => (
                <span className="cs-line" key={li} aria-hidden>
                  {line.map((word, wi) => (
                    <span className={`cs-word ${li === 2 ? "is-accent" : ""}`} key={wi}>
                      <span className="cs-ch-in">
                        {word.split("").map((c, ci) => (
                          <span className="cs-char" key={ci}>
                            {c}
                          </span>
                        ))}
                      </span>
                    </span>
                  ))}
                </span>
              ))}
            </h1>
            <p className="cs-sub cs-hero-fade">
              Ask in plain language. Atlas answers from your documents, cites every claim, and shows each person only what they are allowed to see.
            </p>
            <div className="cs-hero-cta cs-hero-fade">
              <Link to="/signin" className="cs-btn" data-cursor data-magnetic>
                Try the live demo
              </Link>
              <a href="#ch-01" className="cs-link" data-cursor>
                Watch it think ↓
              </a>
            </div>
          </div>
          <div className="cs-scroll" aria-hidden>
            <span>Scroll</span>
            <i />
          </div>
        </section>

        <div className="cs-skew">
          <ChapterAsk />
          <ChapterGate />
          <ChapterMeaning />
          <ChapterAgent />
        </div>

        <section className="cs-hz" id="showcase" aria-label="Inside the product">
          <div className="cs-hz-head">
            <p className="cs-kicker"><span>05</span> Inside</p>
            <h2 className="cs-h2">The product itself, not a mock-up.</h2>
          </div>
          <div className="cs-track">
            {SHOTS.map((s) => (
              <figure className="cs-shot" key={s.t} data-cursor>
                <div className="cs-shot-frame">
                  <img src={s.src} alt={s.t} width={1280} height={809} loading="lazy" />
                </div>
                <figcaption>
                  <b>{s.t}</b>
                  <span>{s.d}</span>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>

        <section className="cs-proof" id="proof">
          <p className="cs-kicker cs-reveal"><span>06</span> Proof</p>
          <h2 className="cs-h2 cs-reveal">Built end to end. Tested like it matters.</h2>
          <div className="cs-stats cs-reveal">
            {STATS.map((s) => (
              <div className="cs-stat" key={s.label}>
                <b>
                  <span className="cs-num" data-to={s.to} data-dec={s.dec}>
                    {s.to.toFixed(s.dec)}
                  </span>
                </b>
                <span>{s.label}</span>
              </div>
            ))}
          </div>
          <ul className="cs-stack cs-reveal" aria-label="Technology">
            {["FastAPI", "Postgres + pgvector", "Row-level security", "React 19", "three.js", "GSAP", "Playwright"].map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </section>

        <section className="cs-cta" id="cta">
          <h2 className="cs-close" aria-label="Ask your first question.">
            <span className="cs-close-mask"><span className="cs-close-line">Ask your</span></span>
            <span className="cs-close-mask"><span className="cs-close-line is-accent">first question.</span></span>
          </h2>
          <div className="cs-glass cs-cta-panel cs-reveal">
            <p>The public demo is read-only and loaded with a fictional company, Northwind Freight. Sign in as Ben, Chloe or Amira and see three different libraries.</p>
            <div className="cs-hero-cta">
              <Link to="/signin" className="cs-btn" data-cursor data-magnetic>
                Open the live demo
              </Link>
              <a href="#top" className="cs-link" data-cursor>
                Back to top ↑
              </a>
            </div>
            <div className="cs-drag cs-glass" data-cursor>Drag me</div>
          </div>
          <footer className="cs-foot">
            <span>Atlas · demo data only</span>
            <span>Built with React, three.js and GSAP</span>
          </footer>
        </section>
      </main>
    </div>
  );
}
