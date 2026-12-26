import { useInView } from "motion/react";
import { memo, useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { slugName } from "../data/questions";
import type { Wall } from "../data/summary";
import { useReducedMotion } from "../motion/useReducedMotion";
import { Odometer } from "./Odometer";
import { SegmentedControl } from "./SegmentedControl";
import { SquashSwitch } from "./SquashSwitch";

const LEVELS = ["L0", "L1", "L2", "L3"].map((l) => ({ value: l, label: l }));
const GROUPS = ["easy", "medium", "hard", "vague"];
const PLAY = ["L0-off", "L1-off", "L2-off"]; // the ladder it climbs once, on its own
const STEP_MS = 1200;
const SPREAD_MS = 360; // the last changed tile starts this long after the first

/** Right answers at `now`, and how many tiles changed since `before`. */
export function wallCounts(wall: Wall, now: string, before: string | null) {
  const i = wall.setups.indexOf(now), j = before ? wall.setups.indexOf(before) : -1;
  let right = 0, fixed = 0, broke = 0;
  for (const q of wall.questions) {
    const a = q.right[i] === "1";
    if (a) right++;
    if (j >= 0 && a !== (q.right[j] === "1")) { if (a) fixed++; else broke++; }
  }
  return { right, fixed, broke };
}

type Q = Wall["questions"][number];

const Tile = memo(function Tile({ q, right, delay, to, tab, onPeek }: {
  q: Q; right: boolean; delay: number; to: string; tab: boolean; onPeek: (q: Q | null) => void;
}) {
  return (
    <Link to={to} className="tile" data-right={right || undefined} data-id={q.id} tabIndex={tab ? 0 : -1}
      style={{ ["--d" as string]: `${delay}ms` }} aria-label={`${q.id}, ${right ? "right" : "wrong"}: ${q.question}`}
      onFocus={() => onPeek(q)} onPointerEnter={() => onPeek(q)} />
  );
});

/**
 * One tile per bank question: filled when the chosen setup got it right. Changing the setup fills or empties
 * only the tiles whose result changed (transform + opacity, CSS, one short stagger). Climbs L0, L1, L2 once
 * when first seen and stops at the first touch; reduced motion shows L2 at once.
 */
export function QuestionWall({ wall }: { wall: Wall }) {
  const reduced = useReducedMotion();
  const root = useRef<HTMLDivElement>(null);
  const seen = useInView(root, { once: true, amount: 0.45 });
  const [state, setState] = useState<{ now: string; before: string | null }>({ now: PLAY[0], before: null });
  const [touched, setTouched] = useState(false);
  const [peek, setPeek] = useState<Q | null>(null);
  const [tabId, setTabId] = useState(wall.questions[0]?.id);
  const go = useCallback((slug: string) => setState((s) => (s.now === slug ? s : { now: slug, before: s.now })), []);

  useEffect(() => {
    if (touched) return;
    if (reduced) { setState({ now: PLAY[2], before: PLAY[1] }); return; }
    if (!seen) return;
    const at = PLAY.indexOf(state.now);
    if (at < 0 || at === PLAY.length - 1) return;
    const t = setTimeout(() => go(PLAY[at + 1]), at === 0 ? STEP_MS / 2 : STEP_MS);
    return () => clearTimeout(t);
  }, [seen, touched, reduced, state.now, go]);

  const [level, reasoning] = [state.now.slice(0, 2), state.now.endsWith("on")];
  const pick = (lv: string, r: boolean) => { setTouched(true); go(`${lv}-${r ? "on" : "off"}`); };
  const { right, fixed, broke } = wallCounts(wall, state.now, state.before);
  const i = wall.setups.indexOf(state.now), j = state.before ? wall.setups.indexOf(state.before) : -1;

  // tiles that changed get a delay by their place among the changed ones, so the wave always lasts the same
  const delays = useMemo(() => {
    const ch = GROUPS.flatMap((g) => wall.questions.filter((q) => q.difficulty === g))
      .filter((q) => j >= 0 && q.right[i] !== q.right[j]);
    return new Map(ch.map((q, k) => [q.id, reduced ? 0 : Math.round((k / Math.max(1, ch.length - 1)) * SPREAD_MS)]));
  }, [wall, i, j, reduced]);

  const onPeek = useCallback((q: Q | null) => { setPeek(q); if (q) setTabId(q.id); }, []);

  // arrow keys move to the nearest tile in that direction (the grid is 20 wide, or 10 on phones)
  const onKey = (e: KeyboardEvent) => {
    const dir = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key];
    const from = (e.target as HTMLElement).closest<HTMLElement>(".tile");
    if (!dir || !from) return;
    e.preventDefault();
    const c = (el: HTMLElement) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
    const [x, y] = c(from);
    let best: HTMLElement | null = null, score = Infinity;
    root.current!.querySelectorAll<HTMLElement>(".tile").forEach((el) => {
      const [tx, ty] = c(el), along = (tx - x) * dir[0] + (ty - y) * dir[1], off = Math.abs((tx - x) * dir[1]) + Math.abs((ty - y) * dir[0]);
      if (el !== from && along > 1 && along + off * 4 < score) { score = along + off * 4; best = el; }
    });
    (best as HTMLElement | null)?.focus();
  };

  return (
    <div ref={root} className="wall" onPointerDown={() => setTouched(true)} onKeyDown={() => setTouched(true)}>
      <div className="wall-side">
        <h3 className="wall-title">{wall.questions.length} questions, one tile each</h3>
        <SegmentedControl label="Context level for the question wall" value={level} options={LEVELS} variant="ground" onChange={(l) => pick(l, reasoning)} />
        <SquashSwitch checked={reasoning} onChange={(r) => pick(level, r)} label={reasoning ? "Reasoning on" : "Reasoning off"} />
        <div className="wall-counts" aria-live={touched ? "polite" : "off"}>
          <p className="wall-right"><Odometer value={String(right)} /> <span>of {wall.questions.length} right</span></p>
          <p className="wall-delta" style={state.before ? undefined : { visibility: "hidden" }}>
            <b><Odometer value={String(fixed)} /></b> fixed, <b><Odometer value={String(broke)} /></b> broke
            <span> since {slugName(state.before ?? PLAY[0])}</span>
          </p>
        </div>
      </div>
      <div className="wall-main">
        <div className="wall-groups" onKeyDown={onKey} onPointerLeave={() => setPeek(null)}>
          {GROUPS.map((g) => {
            const qs = wall.questions.filter((q) => q.difficulty === g);
            return !!qs.length && (
              <div key={g} className="wall-group" role="group" aria-label={`${qs.length} ${g} questions`} data-g={g}>
                <span className="wall-group-name" aria-hidden="true">{g} {qs.length}</span>
                <div className="wall-tiles">
                  {qs.map((q) => {
                    const changed = j >= 0 && q.right[i] !== q.right[j];
                    return <Tile key={q.id} q={q} right={q.right[i] === "1"} delay={delays.get(q.id) ?? 0} tab={q.id === tabId}
                      to={`/results?q=${q.id}&setup=${state.now}${changed ? `&vs=${state.before}` : ""}`} onPeek={onPeek} />;
                  })}
                </div>
              </div>
            );
          })}
        </div>
        <p className="wall-peek">
          {peek ? <><b className="num">{peek.id}</b> {peek.question} <span>{peek.right[i] === "1" ? "Right" : "Wrong"} at {slugName(state.now)}.</span></>
            : <>Filled = right, hollow = wrong. Open a tile to see its answer, its SQL and what changed.</>}
        </p>
      </div>
    </div>
  );
}
