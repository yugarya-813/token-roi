import { animate, motion, useInView, useMotionValue } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode } from "react";
import { CheckDraw } from "../effects/CheckDraw";
import { DecodeText } from "../effects/DecodeText";
import { MagneticButton } from "../effects/MagneticButton";
import { Odometer } from "../effects/Odometer";
import { SegmentedControl } from "../effects/SegmentedControl";
import { SkeletonHandoff } from "../effects/SkeletonHandoff";
import { SquashSwitch } from "../effects/SquashSwitch";
import { QuestionWall } from "../effects/QuestionWall";
import { Sparkline } from "../effects/Sparkline";
import { Link } from "react-router-dom";
import { fmtInt, fmtPct, fmtUsd, useSummary, type Summary, type SampleConfig } from "../data/summary";
import { DUR, EASE, SPRING, spring } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const LEVELS = ["L0", "L1", "L2", "L3"];
const TICK_TOKENS = 100; // one tick on the meter rule = 100 tokens
const TICKS = 100;

export function Home() {
  const load = useSummary();
  const data = load.state === "ready" ? load.data : null;
  useEffect(() => { document.title = "Token ROI Tracker: read the fare before the query runs"; }, []);
  return (
    <>
      <Hero data={data} missing={load.state === "missing"} />
      <HowItWorks />
      <EarlyResults data={data} missing={load.state === "missing"} />
    </>
  );
}

/* ------------------------------------------------------------------ hero */

function Hero({ data, missing }: { data: Summary | null; missing: boolean }) {
  const [level, setLevel] = useState("L2");
  const [reasoning, setReasoning] = useState(false);
  const pick = (lv: string, r: boolean) => data?.sample.configs.find((c) => c.level === lv && c.reasoning === r) ?? null;
  const cfg = pick(level, reasoning);
  const base = data ? pick(data.sample.baseline.level, data.sample.baseline.reasoning) : null;
  const active = LEVELS.indexOf(level);
  // one trend line per key number: that number across L0-L3 for the current reasoning setting (logged runs only)
  const trend = (get: (c: SampleConfig) => number, label: string, format: (v: number) => string) => {
    if (!data) return <div className="spark" aria-hidden="true" />; // same box before data: nothing shifts when it lands
    const row = (r: boolean) => LEVELS.map((lv) => { const c = pick(lv, r); return c ? get(c) : 0; });
    const all = [...row(false), ...row(true)];
    return <Sparkline values={row(reasoning)} labels={LEVELS} active={active} format={format} label={label}
      domain={[Math.min(...all), Math.max(...all)]} />;
  };

  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="wrap hero-grid" style={{ position: "relative", zIndex: 2 }}>
        <h1 id="hero-title" className="hero-h1"><DecodeText text="Read the fare before the query runs." accent="before" /></h1>

        <div className="meter" role="group" aria-label="Fare quote for the sample question">
          <div className="meter-cell tariff-cell">
            <span className="label" id="tariff-label">Tariff: context level</span>
            <SegmentedControl label="Context level" value={level} onChange={setLevel}
              options={LEVELS.map((l) => ({ value: l, label: l }))} />
            <SquashSwitch checked={reasoning} onChange={setReasoning} label={reasoning ? "Reasoning on" : "Reasoning off"} />
            <p className="quoting" aria-live="polite">
              Quoting {level} · reasoning {reasoning ? "on" : "off"}{data ? ` · ${data.model}` : ""}
            </p>
          </div>
          <Readout label="Tokens" value={cfg ? fmtInt(cfg.tokens) : "--"}
            spark={trend((c) => c.tokens, "Tokens", fmtInt)}
            delta={cfg && base ? signed(cfg.tokens - base.tokens, fmtInt) : null} />
          <Readout label="Est. $ per 100 questions" value={cfg ? fmtUsd(cfg.est_usd * 100) : "--"}
            spark={trend((c) => c.est_usd * 100, "Est. $ per 100 questions", fmtUsd)}
            delta={cfg && base ? signed((cfg.est_usd - base.est_usd) * 100, fmtUsd) : null} />
          <Readout label="Chance right" value={cfg ? fmtPct(cfg.chance_right) : "--"} className="chance-cell"
            spark={trend((c) => c.chance_right, "Chance right", fmtPct)}
            delta={cfg && base ? `${signed(Math.round((cfg.chance_right - base.chance_right) * 100), String)} pts` : null}
            note={cfg ? `${cfg.chance_n} logged ${data!.sample.difficulty} questions` : "\u00a0"} />
          <div className="meter-cell question-cell">
            <span className="label">Question {data?.sample.id ?? ""} · {data?.sample.difficulty ?? ""}</span>
            <p className="question">{data ? data.sample.question : "Sample question loads from the grid export."}</p>
            <p className="question-run" style={cfg ? undefined : { visibility: "hidden" }}>This run's answer: {cfg?.correct ? "right" : "wrong"}</p>
          </div>
          <TickRule tokens={cfg?.tokens ?? 0} baseline={base?.tokens ?? 0} />
        </div>

        <div className="cta">
          <MagneticButton className="btn-primary" onClick={() => document.getElementById("results")?.scrollIntoView({ behavior: "smooth" })}>
            See the results
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M9 3v12M4 10l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" /></svg>
          </MagneticButton>
          <p>Tokens, est. cost and chance right per context level, priced against the extra right answers they buy, before anything runs.{" "}
            <Link to="/ask#own" className="btn-link">Price your own question</Link></p>
        </div>

        <div className="basis">
          <span className="label">How to read the meter</span>
          <p>
            Tokens and est. $ are this question's own logged run at the chosen setup. Chance right is the share of
            {cfg ? ` ${cfg.chance_n} ` : " "}logged {data?.sample.difficulty ?? "medium"} questions that setup answered right.
            Running the query is the step you can't take back; the quote comes first.
            Every figure comes from a logged run on generated fake data.
          </p>
        </div>
        <Ticket cfg={cfg} data={data} missing={missing} />
      </div>
    </section>
  );
}

function signed<T extends number>(n: T, fmt: (x: number) => string) {
  return n === 0 ? "±0" : n > 0 ? `+${fmt(n)}` : `-${fmt(-n)}`;
}

function Readout({ label, value, delta, note, spark, className = "" }: {
  label: string; value: string; delta: string | null; note?: string; spark?: ReactNode; className?: string;
}) {
  return (
    <div className={`meter-cell readout-cell ${className}`}>
      <span className="label">{label}</span>
      <div className="readout">{value === "--" ? value : <Odometer value={value} />}</div>
      {spark}
      <p className="delta">{delta ? <><b>{delta}</b> vs L0 without reasoning</> : "Baseline"}{note ? <><br />{note}</> : null}</p>
    </div>
  );
}

export function TickRule({ tokens, baseline }: { tokens: number; baseline: number }) {
  const narrow = useNarrow();
  const per = narrow ? TICK_TOKENS * 2 : TICK_TOKENS; // phones: 50 wider ticks instead of 100 hairlines
  const count = narrow ? TICKS / 2 : TICKS;
  const lit = Math.min(count, Math.round(tokens / per));
  const base = Math.min(count, Math.max(1, Math.round(baseline / per)));
  const reduced = useReducedMotion();
  const p = lit / count;
  const t = reduced ? { duration: 0 } : SPRING;
  const row = Array.from({ length: count }, (_, i) => <span key={i} data-base={i === base - 1 || undefined} />);
  // The lit layer is a window that slides on the spring; its row slides back by the same amount, so the
  // ticks stay put and only the lit edge moves (transform only).
  return (
    <>
      <div className="ticks" aria-hidden="true">
        <div className="ticks-inner">
          <div className="ticks-row dim">{row}</div>
          <motion.div className="ticks-clip" initial={false} animate={{ x: `${(p - 1) * 100}%` }} transition={t}>
            <motion.div className="ticks-row" initial={false} animate={{ x: `${(1 - p) * 100}%` }} transition={t}>{row}</motion.div>
          </motion.div>
        </div>
      </div>
      <span className="label ticks-caption">Each tick = {per} tokens · notch = L0 without reasoning</span>
    </>
  );
}

function useNarrow() {
  const q = "(max-width: 640px)";
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && !!window.matchMedia?.(q).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(q);
    if (!mq) return;
    const on = () => setNarrow(mq.matches);
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return narrow;
}

function Ticket({ cfg, data, missing }: { cfg: SampleConfig | null; data: Summary | null; missing: boolean }) {
  const v = cfg?.verdict;
  const play = `${cfg?.level}-${cfg?.reasoning}`;
  return (
    <aside className="ticket lift" aria-live="polite" aria-label="Verdict">
      <TicketFeed play={play}>
      {missing ? (
        <p>No grid data yet. Run <code className="num">python scripts/export_dashboard.py</code> to print a ticket.</p>
      ) : !cfg ? (
        <p>Loading the quote…</p>
      ) : !v ? (
        <>
          <div className="ticket-head tone-base" style={{ marginTop: 0 }}><BaseMark /><span className="ticket-verdict">Baseline fare</span></div>
          <p>L0 without reasoning is the cheapest setup. Pick another tariff or turn reasoning on to see whether the extra tokens are worth it.</p>
        </>
      ) : (
        <>
          <div className={`ticket-head tone-${v.color}`} style={{ marginTop: 0 }}>
            {v.color === "green" ? <CheckDraw play={play} /> : v.color === "yellow" ? <CloseMark /> : <CrossMark />}
            <span className="ticket-verdict">{v.label}</span>
          </div>
          <p>{v.sentence}</p>
          <div className="ticket-rows">
            <div><span>Est. $, value of a right answer</span><b>{fmtUsd(data!.value_of_right_answer)}</b></div>
            {v.tokens_per_extra_right != null && <div><span>Tokens per extra right answer</span><b>{fmtInt(v.tokens_per_extra_right)}</b></div>}
            <div><span>Chance right basis</span><b>{cfg.chance_n} {data!.sample.difficulty} questions</b></div>
          </div>
        </>
      )}
      </TicketFeed>
    </aside>
  );
}

/** The ticket body feeds out of the meter (short translateY) each time a new verdict prints. */
function TicketFeed({ play, children }: { play: string; children: React.ReactNode }) {
  const reduced = useReducedMotion();
  return (
    <motion.div key={play} initial={reduced ? false : { y: -10, opacity: 0.4 }} animate={{ y: 0, opacity: 1 }}
      transition={{ duration: DUR.base, ease: EASE }}>
      {children}
    </motion.div>
  );
}

export const BaseMark = () => (
  <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" className="check"><circle cx="14" cy="14" r="12" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M8 14h12" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
);
export const CloseMark = () => (
  <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" className="check"><circle cx="14" cy="14" r="12" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M14 8v8M14 19.5v.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
);
export const CrossMark = () => (
  <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" className="check"><circle cx="14" cy="14" r="12" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M10 10l8 8M18 10l-8 8" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
);

/* ------------------------------------------------------------------ how it works */

const STEPS = [
  { title: "Set the context level", body: "L0 sends only table and column names. L1 adds descriptions and sample values, L2 business definitions, L3 worked example questions." },
  { title: "Quote before running", body: "Each setup gets a quote: tokens, est. cost and chance right, from a pre-flight model trained on logged runs and checked on questions it never saw." },
  { title: "Read the verdict", body: "A richer setup is worth it when each extra right answer costs less than 80% of what a right answer is worth to you ($1.00 by default)." },
  { title: "Route and run", body: "The router picks the setup worth most to you. A guard allows only one read-only SELECT, a scan check stops oversized or uncheckable queries, and every run logs its real tokens, data scanned and est. cost." },
];

function HowItWorks() {
  return (
    <section className="section" aria-labelledby="how-title">
      <div className="wrap">
        <h2 id="how-title">How a quote is made</h2>
        <ol className="route" style={{ listStyle: "none", padding: 0 }}>
          {STEPS.map((s) => (
            <li key={s.title} className="stop lift">
              <h3>{s.title}</h3>
              <p>{s.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ early results */

function EarlyResults({ data, missing }: { data: Summary | null; missing: boolean }) {
  const complete = !!data && data.runs_logged >= data.runs_total;
  return (
    <section id="results" className="section" aria-labelledby="results-title" style={{ scrollMarginTop: 16 }}>
      <div className="wrap">
        <div className="results-head">
          <div>
            <h2 id="results-title">Measured</h2>
            <p className="section-intro">
              Every question in the bank at every context level, with reasoning off and on, graded against a stored correct answer.
              Accuracy is the share answered right; cost is the average est. $ for 100 questions like these.
            </p>
          </div>
          {data && (
            complete
              ? <span className="progress-tag">Grid complete, <b>n = {fmtInt(data.runs_logged)}</b> runs</span>
              : <span className="progress-tag">Grid in progress, <b>n = {fmtInt(data.runs_logged)}</b> of {fmtInt(data.runs_total)} runs</span>
          )}
        </div>
        {data?.wall && <QuestionWall wall={data.wall} />}
        {missing ? (
          <p className="empty" style={{ marginTop: 40 }}>No grid data exported yet. Run <code>python scripts/export_dashboard.py</code>, then reload.</p>
        ) : (
          <SkeletonHandoff ready={!!data} label="Loading results" skeleton={<ChartSkeleton />}>
            {data && <Chart data={data} />}
          </SkeletonHandoff>
        )}
        {data?.budget && (
          <p className="budget-link">What would this cost your team each month? <Link to="/budget" className="btn-link">Work out a budget</Link></p>
        )}
        {data?.unseen && <UnseenLine unseen={data.unseen} />}
        {data?.router && <RouterLine data={data} />}
        {data && (
          <p className="footnote">
            {data.estimate_note} Model {data.model}. Exported {new Date(data.generated_at).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })} from logs/runs.duckdb. All data is fake.
          </p>
        )}
      </div>
    </section>
  );
}

/** One line on the questions written after the grid: does the best-value setup hold up on new questions? */
function UnseenLine({ unseen }: { unseen: NonNullable<Summary["unseen"]> }) {
  if (unseen.runs_logged < unseen.runs_total) {
    return (
      <p className="unseen-line">
        Testing on {unseen.questions_total} new questions: <b>{fmtInt(unseen.runs_logged)}</b> of {fmtInt(unseen.runs_total)} runs logged.
      </p>
    );
  }
  const stat = (lv: string, r: boolean) => unseen.by_config.find((c) => c.level === lv && c.reasoning === r);
  const part = (lv: string, r: boolean, name: string) => {
    const c = stat(lv, r);
    if (!c || c.avg_est_usd == null) return null;
    return <><b>{c.right}/{c.n}</b> right for {name}, est. {fmtUsd(c.avg_est_usd * 100)} per 100 questions</>;
  };
  const cheap = part("L2", false, "L2 without reasoning"), rich = part("L3", true, "L3 with reasoning");
  return (
    <p className="unseen-line">
      <span className="label">Tested on new questions</span>
      {unseen.questions_total} questions written after the grid, never used in training: {cheap}{cheap && rich && "; "}{rich}.
    </p>
  );
}

/** One line on the router, scan limit and safety results, linking to Analysis. */
function RouterLine({ data }: { data: Summary }) {
  const bank = data.router?.bank ?? [];
  const l2 = bank.find((p) => p.policy.startsWith("Always L2 reasoning off"));
  const vr = bank.find((p) => p.policy.includes("+ scan limit"));
  const s = data.safety;
  if (!l2 || !vr) return null;
  return (
    <p className="unseen-line">
      <span className="label">Router, scan limit, safety</span>
      A per-question router gets <b>{vr.right}/{vr.n}</b> right for est. {fmtUsd(vr.usd_pre_100)} per 100 questions, against{" "}
      <b>{l2.right}/{l2.n}</b> for est. {fmtUsd(l2.usd_100)} with always L2 without reasoning, so it doesn't pay off here.
      {data.scan && <> A scan check stops queries over {data.router?.limit ? `${Math.round(data.router.limit / 1e6).toLocaleString("en-US")} MB` : "the limit"} or that can't be checked ({data.scan.recheck.still} of {fmtInt(data.scan.sweep[0]?.runs ?? 0)} logged).</>}
      {s && <> In {s.live.length} live prompt-injection attempts, forbidden SQL run: <b>{s.forbidden_run}</b>.</>}{" "}
      <Link to="/analysis">See the analysis</Link>
    </p>
  );
}

function ChartSkeleton() {
  return (
    <div className="skel">
      {LEVELS.map((l) => (
        <div key={l} className="skel-row">
          <span className="chart-level">{l}</span>
          <div className="bars"><span className="skel-bar" /><span className="skel-bar" /></div>
        </div>
      ))}
    </div>
  );
}

export function Chart({ data }: { data: Summary }) {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { once: true, amount: 0.3 });
  const reduced = useReducedMotion();
  const stat = (lv: string, r: boolean) => data.by_config.find((c) => c.level === lv && c.reasoning === r);
  const hover = useChartHover(ref, reduced);
  return (
    <div ref={ref} className="chart" onPointerMove={hover.move} onPointerLeave={hover.leave} onFocus={hover.focus} onBlur={hover.blur}>
      <div className="chart-row head">
        <span className="label">Level</span>
        <span className="label">Accuracy</span>
        <span className="label chart-head-cost">Est. $ / 100 q, off</span>
        <span className="label chart-head-cost">Est. $ / 100 q, on</span>
      </div>
      {LEVELS.map((lv) => {
        const off = stat(lv, false), on = stat(lv, true);
        return (
          <div key={lv} className="chart-row">
            <span className="chart-level">{lv}</span>
            <div className="bars">
              {[off, on].map((s, i) => s && s.accuracy != null && (
                <div key={i} className="bar" data-on={i === 1 || undefined}>
                  <div className="bar-track" role="img" tabIndex={0} data-acc={s.accuracy}
                    data-tip={`${lv} · reasoning ${i ? "on" : "off"} · ${fmtPct(s.accuracy)} right · n = ${s.n}${s.avg_est_usd != null ? ` · est. ${fmtUsd(s.avg_est_usd * 100)} / 100 q` : ""}`}
                    aria-label={`${lv} reasoning ${i ? "on" : "off"}: ${fmtPct(s.accuracy)} right of ${s.n}`}>
                    <motion.div className="bar-fill" initial={{ scaleX: reduced ? s.accuracy : 0 }}
                      animate={{ scaleX: seen || reduced ? s.accuracy : 0 }}
                      transition={reduced ? { duration: 0 } : spring(0.12 + i * 0.06)} />
                  </div>
                  <span className="bar-val"><Odometer value={fmtPct(s.accuracy)} trigger="inView" active={seen} /></span>
                </div>
              ))}
            </div>
            {[off, on].map((s, i) => (
              <span key={i} className="chart-cost">
                {s?.avg_est_usd != null ? <Odometer value={fmtUsd(s.avg_est_usd * 100)} trigger="inView" active={seen} /> : "--"}
                <small><span className="mobile-only">est. $ / 100 q, {i ? "on" : "off"} · </span>n = {s?.n ?? 0}</small>
              </span>
            ))}
          </div>
        );
      })}
      <div className="legend"><span><i />Reasoning off</span><span><i className="on" />Reasoning on</span></div>
      {hover.overlay}
    </div>
  );
}

/**
 * Crosshair for the results bars: a vertical guide at the nearest bar's value, a dot on its end and a
 * tooltip that glides (shared spring) from bar to bar. Pointer (not touch) and keyboard focus.
 */
function useChartHover(ref: React.RefObject<HTMLDivElement | null>, reduced: boolean) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [text, setText] = useState("");
  const tipEl = useRef<HTMLSpanElement>(null);
  const shown = useRef(false);
  const gx = useMotionValue(0), dy = useMotionValue(0), tx = useMotionValue(0), ty = useMotionValue(0);

  const pick = (track: HTMLElement) => {
    const chart = ref.current!.getBoundingClientRect(), r = track.getBoundingClientRect();
    const acc = Number(track.dataset.acc);
    setTip({ x: r.left - chart.left + acc * r.width, y: r.top - chart.top + r.height / 2, text: track.dataset.tip ?? "" });
    setText(track.dataset.tip ?? "");
  };
  const move = (e: PointerEvent) => {
    if (e.pointerType === "touch" || !ref.current) return;
    let best: HTMLElement | null = null, dist = Infinity;
    ref.current.querySelectorAll<HTMLElement>(".bar-track").forEach((t) => {
      const r = t.getBoundingClientRect(), d = Math.abs(r.top + r.height / 2 - e.clientY);
      if (d < dist) { dist = d; best = t; }
    });
    if (best) pick(best);
  };
  const focus = (e: FocusEvent) => { if ((e.target as HTMLElement).classList.contains("bar-track")) pick(e.target as HTMLElement); };
  const leave = () => setTip(null);
  const blur = (e: FocusEvent) => { if (!ref.current?.contains(e.relatedTarget as Node | null)) setTip(null); };

  useLayoutEffect(() => {
    if (!tip || !ref.current) { shown.current = false; return; }
    const cw = ref.current.clientWidth, tw = tipEl.current?.offsetWidth ?? 0, th = tipEl.current?.offsetHeight ?? 0;
    const nx = tip.x + 14 + tw > cw ? tip.x - 14 - tw : tip.x + 14;
    const ny = tip.y - th / 2;
    if (!shown.current || reduced) { gx.jump(tip.x); dy.jump(tip.y); tx.jump(nx); ty.jump(ny); shown.current = true; return; }
    [[gx, tip.x], [dy, tip.y], [tx, nx], [ty, ny]].forEach(([v, to]) => animate(v as typeof gx, to as number, SPRING));
  }, [tip]); // eslint-disable-line react-hooks/exhaustive-deps

  const fade = { duration: reduced ? 0 : DUR.fast, ease: EASE };
  const on = { opacity: tip ? 1 : 0 };
  const overlay = (
    <div className="chart-hover" aria-hidden="true">
      <motion.span className="chart-guide" style={{ x: gx }} initial={false} animate={on} transition={fade} />
      <motion.span className="chart-dot" style={{ x: gx, y: dy }} initial={false} animate={on} transition={fade} />
      <motion.span ref={tipEl} className="chart-tip" style={{ x: tx, y: ty }} initial={false} animate={on} transition={fade}>{text}</motion.span>
    </div>
  );
  return { move, focus, leave, blur, overlay };
}
