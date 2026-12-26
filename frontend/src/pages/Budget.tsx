import { motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Loading, Mark, Missing, PageHead, usePageTitle } from "../components/Page";
import { advise, cleanVolume, fromSlider, monthOf, toSlider, VOLUME } from "../data/budget";
import { fmtUsd } from "../data/policy";
import { fmtInt, useSummary, type BudgetData } from "../data/summary";
import { Odometer } from "../effects/Odometer";
import { SegmentedControl } from "../effects/SegmentedControl";
import { SquashSwitch } from "../effects/SquashSwitch";
import { SPRING, spring } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const LEVELS = ["L0", "L1", "L2", "L3"].map((l) => ({ value: l, label: l }));

export function Budget() {
  const load = useSummary();
  usePageTitle("Budget");
  const d = load.state === "ready" ? load.data.budget : null;
  return (
    <section className="wrap page">
      <PageHead title="Budget" lede={<>What would this cost your team? Set how many questions you ask in a month and the setup
        you run today. The page scales the logged averages and compares your setup with the best-value one.</>} />
      {load.state === "loading" ? <Loading what="the results" /> : !d ? <Missing file="summary.json" /> : (
        <Planner d={d} model={load.state === "ready" ? load.data.model : ""} />
      )}
    </section>
  );
}

function Planner({ d, model }: { d: BudgetData; model: string }) {
  const [params, setParams] = useSearchParams();
  const has = (s: string | null) => !!s && d.setups.some((x) => x.setup === s);
  const [n, setN] = useState(() => cleanVolume(params.get("n")) ?? VOLUME.start);
  const [now, setNow] = useState(() => (has(params.get("now")) ? params.get("now")! : "L3-on"));
  const [text, setText] = useState<string | null>(null); // the typed value while the field is being edited
  // keep the link shareable; wait for a pause so dragging the slider doesn't flood the history API
  useEffect(() => {
    if (params.get("n") === String(n) && params.get("now") === now) return;
    const t = setTimeout(() => setParams({ n: String(n), now }, { replace: true }), 250);
    return () => clearTimeout(t);
  }, [n, now, params, setParams]);

  const months = useMemo(() => d.setups.map((s) => monthOf(s, n)), [d, n]);
  const top = Math.max(...months.map((m) => m.usd));
  const a = advise(d, now, n);
  const cur = d.setups.find((s) => s.setup === now)!;
  const reduced = useReducedMotion();
  const commit = () => { const v = cleanVolume(text); if (v) setN(v); setText(null); };
  const level = now.slice(0, 2), reasoning = now.endsWith("on");
  const pick = (lv: string, r: boolean) => setNow(`${lv}-${r ? "on" : "off"}`);

  return (
    <>
      <div className="budget-top">
        <div className="panel budget-inputs">
          <div>
            <label htmlFor="volume" className="budget-label">Questions a month</label>
            <input id="volume" className="budget-n" inputMode="numeric" value={text ?? fmtInt(n)}
              onFocus={(e) => { setText(String(n)); const el = e.currentTarget; requestAnimationFrame(() => el.select()); }}
              onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
            <input type="range" className="range" min={0} max={100} step={1} value={Math.round(toSlider(n))} aria-label="Questions a month, slider"
              aria-valuetext={`${fmtInt(n)} questions a month`} style={{ ["--p" as string]: `${toSlider(n)}%` }}
              onChange={(e) => setN(fromSlider(Number(e.target.value)))} />
            <p className="budget-ends num" aria-hidden="true"><span>{fmtInt(VOLUME.min)}</span><span>{fmtInt(VOLUME.max)}</span></p>
          </div>
          <div>
            <span className="budget-label">Your setup today</span>
            <div className="budget-setup">
              <SegmentedControl label="Your context level today" options={LEVELS} value={level} variant="panel" onChange={(l) => pick(l, reasoning)} />
              <SquashSwitch checked={reasoning} onChange={(r) => pick(level, r)} label={reasoning ? "Reasoning on" : "Reasoning off"} />
            </div>
            <p className="field-note">L0 sends table and column names, L1 adds descriptions, L2 business rules, L3 worked examples.</p>
          </div>
        </div>
        <motion.aside key={`${now}-${a.label}`} className="ticket ticket-side" aria-live="polite" aria-label="Budget advice"
          initial={reduced ? false : { opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} transition={SPRING}>
          <div className={`ticket-head tone-${a.color}`} style={{ marginTop: 0 }}><Mark color={a.color} play={now} />
            <motion.span className="ticket-verdict stamp" initial={reduced ? false : { scale: 1.06, opacity: 0.4 }}
              animate={{ scale: 1, opacity: 1 }} transition={spring(0.08)}>{a.label}</motion.span></div>
          <p>{a.sentence}</p>
          {now !== d.best && (
            <div className="ticket-rows">
              <div><span>Switching, on the same {cur.n} questions</span><b>{cur.best_fixes} fixed, {cur.best_breaks} broke</b></div>
              <div><span>Bigger than noise (McNemar)</span><b>{cur.real ? "yes" : "no"}</b></div>
            </div>
          )}
        </motion.aside>
      </div>

      <h2 className="h3">Your month at every setup</h2>
      <div className="table-scroll">
        <table className="dtable budget-table">
          <caption className="sr-only">Estimated monthly cost and right answers for {fmtInt(n)} questions, per setup</caption>
          <thead><tr><th scope="col">Setup</th><th scope="col">Est. $ a month</th><th scope="col" className="r">Right answers (95% range)</th>
            <th scope="col" className="r">Wrong answers</th></tr></thead>
          <tbody>
            {months.map((m, i) => (
              <tr key={m.slug} data-now={m.slug === now || undefined}>
                <th scope="row">
                  <button type="button" className="row-btn" aria-pressed={m.slug === now} onClick={() => setNow(m.slug)}>{m.name}</button>
                  {m.slug === d.best && <span className="pick-tag">best value</span>}
                  {m.slug === now && <span className="now-tag">today</span>}
                </th>
                <td className="num"><div className="budget-cost">
                  <span className="budget-track" aria-hidden="true"><motion.span className="budget-bar" style={{ width: `${(m.usd / top) * 100}%` }}
                    initial={reduced ? false : { scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true }} transition={spring(i * 0.03)} /></span>
                  <Odometer value={fmtUsd(m.usd)} /></div></td>
                <td className="r num"><Odometer value={fmtInt(m.right)} /><small>{fmtInt(m.lo)}–{fmtInt(m.hi)}</small></td>
                <td className="r num"><Odometer value={fmtInt(m.wrong)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="footnote">Estimates: average est. $ per logged question x your volume, and the share right (n = {d.setups[0].n} per setup) x your volume.
        Cost grows evenly with volume, so the best-value setup stays the same at any size. It is the richest setup whose extra right answers
        cost well under {fmtUsd(d.value)} each and whose gain is bigger than noise. Data-scan charges are not included. One model ({model}) on
        generated fake data, so your own numbers will differ.</p>
    </>
  );
}
