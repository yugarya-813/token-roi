import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHead } from "../components/Page";
import { fmtBytes, fmtUsd } from "../data/policy";
import { DEFAULTS, LIMITS, useSettings, type Settings as S } from "../data/settings";
import { useSummary } from "../data/summary";

const VALUE_STEPS = [0.01, 0.1, 0.25, 0.5, 1, 2, 5, 10, 25, 50, 100];
const SCAN_STEPS = [50, 100, 200, 300, 500, 1000, 2000];

function step(list: number[], x: number, dir: 1 | -1): number {
  if (dir > 0) return list.find((v) => v > x + 1e-9) ?? list[list.length - 1];
  return [...list].reverse().find((v) => v < x - 1e-9) ?? list[0];
}

export function Settings() {
  const [s, set] = useSettings();
  const load = useSummary();
  const scan = load.state === "ready" ? load.data.scan : undefined;
  const [valueText, setValueText] = useState(s.value.toFixed(2));
  const [saved, setSaved] = useState(false);
  useEffect(() => setValueText(s.value.toFixed(2)), [s.value]);
  useEffect(() => {
    if (!saved) return;
    const t = setTimeout(() => setSaved(false), 1600);
    return () => clearTimeout(t);
  }, [saved]);
  const update = (patch: Partial<S>) => { set({ ...s, ...patch }); setSaved(true); };
  const commitValue = () => {
    const v = Number(valueText.replace(/[$,\s]/g, ""));
    if (Number.isFinite(v) && v > 0) update({ value: v }); else setValueText(s.value.toFixed(2));
  };
  const isDefault = s.value === DEFAULTS.value && s.maxScanMb === DEFAULTS.maxScanMb && s.onUnchecked === DEFAULTS.onUnchecked;

  return (
    <section className="wrap page">
      <PageHead title="Settings" lede={<>Two numbers drive every quote on this site: what a right answer is worth to you, and
        the most data one query may scan. Changing them re-runs the router and the worth-it verdicts on the <Link to="/ask">Ask</Link> page.
        The logged runs never change.</>} />

      <div className="settings-grid">
        <fieldset className="panel field">
          <legend className="label">Value of a right answer</legend>
          <p className="field-help">A richer setup is worth it when each extra right answer costs less than 80% of this.
            The router picks the setup with the highest chance right x this value - est. $.</p>
          <div className="stepper">
            <button type="button" className="icon-btn" aria-label="Lower the value"
              onClick={() => update({ value: step(VALUE_STEPS, s.value, -1) })} disabled={s.value <= LIMITS.value[0]}>−</button>
            <label className="stepper-input">
              <span aria-hidden="true">$</span>
              <input inputMode="decimal" aria-label="Value of a right answer in dollars" value={valueText} onChange={(e) => setValueText(e.target.value)}
                onBlur={commitValue} onKeyDown={(e) => e.key === "Enter" && commitValue()} />
            </label>
            <button type="button" className="icon-btn" aria-label="Raise the value"
              onClick={() => update({ value: step(VALUE_STEPS, s.value, 1) })} disabled={s.value >= LIMITS.value[1]}>+</button>
          </div>
          <p className="field-note num">{fmtUsd(LIMITS.value[0])} to {fmtUsd(LIMITS.value[1])}. Default {fmtUsd(DEFAULTS.value)}.</p>
        </fieldset>

        <fieldset className="panel field">
          <legend className="label">Max data scanned per query</legend>
          <p className="field-help">A query whose free BigQuery dry run says it would scan more is not run.
            {scan && <> The largest logged query scans {fmtBytes(scan.max_scan_bytes)}.</>}</p>
          <div className="stepper">
            <button type="button" className="icon-btn" aria-label="Lower the scan limit"
              onClick={() => update({ maxScanMb: step(SCAN_STEPS, s.maxScanMb, -1) })} disabled={s.maxScanMb <= LIMITS.maxScanMb[0]}>−</button>
            <output className="stepper-out num" aria-live="polite" aria-label="Scan limit">{fmtBytes(s.maxScanMb * 1e6)}</output>
            <button type="button" className="icon-btn" aria-label="Raise the scan limit"
              onClick={() => update({ maxScanMb: step(SCAN_STEPS, s.maxScanMb, 1) })} disabled={s.maxScanMb >= LIMITS.maxScanMb[1]}>+</button>
          </div>
          <p className="field-note num">{fmtBytes(LIMITS.maxScanMb[0] * 1e6)} to {fmtBytes(LIMITS.maxScanMb[1] * 1e6)}. Default {fmtBytes(DEFAULTS.maxScanMb * 1e6)}.</p>
        </fieldset>

        <fieldset className="panel field">
          <legend className="label">If a query's scan can't be checked</legend>
          <p className="field-help">
            {scan ? <>The dry run still fails for {scan.recheck.still} of {scan.sweep[0]?.runs} logged queries
              ({scan.recheck.still_errors?.join(", ") ?? "unsupported by BigQuery"}). </> : null}
            Blocking is safer; running it anyway can keep a right answer.</p>
          <div className="choice" role="radiogroup" aria-label="If a query's scan can't be checked">
            {(["block", "allow"] as const).map((o) => (
              <button key={o} type="button" role="radio" aria-checked={s.onUnchecked === o}
                className="choice-btn" data-active={s.onUnchecked === o || undefined} onClick={() => update({ onUnchecked: o })}>
                {o === "block" ? "Block it (default)" : "Run it anyway"}
              </button>
            ))}
          </div>
        </fieldset>
      </div>

      <div className="settings-foot">
        <button type="button" className="btn-ghost" onClick={() => { set(null); setSaved(true); }} disabled={isDefault}>Reset to defaults</button>
        <span className="label" role="status" aria-live="polite">{saved ? "Saved in this browser" : ""}</span>
      </div>
      <p className="footnote">Settings stay in this browser (local storage); nothing is sent anywhere. This static site
        replays logged runs and does not run queries. Dollar figures are estimates: tokens x public paid price.</p>
    </section>
  );
}
