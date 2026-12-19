import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "../motion/useReducedMotion";

const GLYPHS = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789$#%";
const TOTAL_MS = 500;
let played = false; // once per page load, never again on navigation or scroll

/** Headline text that scrambles briefly on first load, then resolves left to right. */
export function DecodeText({ text, className, accent }: { text: string; className?: string; accent?: string }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState<string>(() => (played || reduced ? text : scramble(text, 0)));
  const raf = useRef(0);

  useEffect(() => {
    if (played || reduced) {
      setShown(text);
      return;
    }
    played = true;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / TOTAL_MS);
      setShown(scramble(text, t));
      if (t < 1) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [text, reduced]);

  const a0 = accent ? text.indexOf(accent) : -1;
  const a1 = a0 >= 0 ? a0 + accent!.length : -1;
  // words stay unbreakable groups; real spaces between them keep normal line wrapping
  const words: { start: number; word: string }[] = [];
  text.replace(/\S+/g, (w, at: number) => { words.push({ start: at, word: w }); return w; });
  return (
    <span className={className} aria-label={text} role="text">
      {words.map(({ start, word }, wi) => (
        <span key={wi}>
          {wi > 0 && " "}
          <span aria-hidden="true" style={{ display: "inline-block", whiteSpace: "nowrap" }}>
            {word.split("").map((ch, j) => {
              const i = start + j;
              return (
                // the real character holds the width; the scrambled one sits on top, so nothing reflows
                <span key={j} data-accent={(i >= a0 && i < a1) || undefined} style={{ position: "relative", display: "inline-block" }}>
                  <span style={{ visibility: shown[i] === ch ? "visible" : "hidden" }}>{ch}</span>
                  {shown[i] !== ch && (
                    <span style={{ position: "absolute", left: 0, top: 0, width: "100%", textAlign: "center" }}>{shown[i]}</span>
                  )}
                </span>
              );
            })}
          </span>
        </span>
      ))}
    </span>
  );
}

/** t in 0..1: characters left of the sweep are resolved, the rest are random glyphs. */
export function scramble(text: string, t: number): string {
  const resolved = Math.floor(t * text.length);
  return text
    .split("")
    .map((ch, i) => (i < resolved || ch === " " ? ch : GLYPHS[(Math.random() * GLYPHS.length) | 0]))
    .join("");
}
