import { useEffect, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { api } from "../api";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

type Box = { left: number; top: number; width: number; height: number };

/** Renders one PDF page and highlights the text that appears in the cited excerpt. */
export default function PdfPreview({
  documentId,
  page,
  excerpt,
}: {
  documentId: string;
  page: number;
  excerpt: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [pages, setPages] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    (async () => {
      try {
        const blob = await api.fileBlob(documentId);
        const pdf = await pdfjs.getDocument({ data: await blob.arrayBuffer() }).promise;
        if (cancelled) return;
        setPages(pdf.numPages);
        const pg = await pdf.getPage(Math.min(Math.max(page, 1), pdf.numPages));
        const width = wrapRef.current?.clientWidth || 380;
        const base = pg.getViewport({ scale: 1 });
        const viewport = pg.getViewport({ scale: width / base.width });
        const canvas = canvasRef.current!;
        const ratio = window.devicePixelRatio || 1;
        canvas.width = Math.floor(viewport.width * ratio);
        canvas.height = Math.floor(viewport.height * ratio);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;
        const ctx = canvas.getContext("2d")!;
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        await pg.render({ canvasContext: ctx, canvas, viewport }).promise;

        const target = norm(excerpt);
        const text = await pg.getTextContent();
        const found: Box[] = [];
        for (const item of text.items) {
          if (!("str" in item)) continue;
          const t = norm(item.str);
          if (t.length < 4 || !target.includes(t)) continue;
          const m = pdfjs.Util.transform(viewport.transform, item.transform);
          const h = Math.hypot(m[2], m[3]);
          found.push({ left: m[4], top: m[5] - h, width: item.width * viewport.scale, height: h * 1.15 });
        }
        if (cancelled) return;
        setSize({ w: viewport.width, h: viewport.height });
        setBoxes(found);
        setState("ready");
      } catch {
        if (!cancelled) setState("error");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [documentId, page, excerpt]);

  return (
    <div ref={wrapRef} className="pdf-wrap">
      {state === "loading" && <div className="muted pad">Loading page…</div>}
      {state === "error" && <div className="callout danger">The document preview could not be loaded.</div>}
      <div className="pdf-page" style={{ width: size.w || undefined, height: size.h || undefined, display: state === "ready" ? "block" : "none" }}>
        <canvas ref={canvasRef} />
        {boxes.map((b, i) => (
          <div key={i} className="hl" style={b} />
        ))}
      </div>
      {state === "ready" && (
        <div className="muted small">
          Page {page} of {pages}
          {boxes.length === 0 && " · cited text could not be located on the page image"}
        </div>
      )}
    </div>
  );
}
