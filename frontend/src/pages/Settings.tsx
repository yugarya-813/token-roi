import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PageHead, usePageTitle } from "../components/Page";
import { fmtBytes, fmtUsd } from "../data/policy";
import { DEFAULTS, LIMITS, useSettings, type Settings as S } from "../data/settings";
import { useSummary } from "../data/summary";
import { Odometer } from "../effects/Odometer";
import { useRevealGroup } from "../effects/Reveal";
import { SegmentedControl } from "../effects/SegmentedControl";
import { Toast } from "../effects/Toast";
import { useReducedMotion } from "../motion/useReducedMotion";

const CHOICES = [{ value: "block", label: "Block it (default)" }, { value: "allow", label: "Run it anyway" }];

/** +/- with a small press (respects reduced motion). */
function StepBtn({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled: boolean; children: string }) {
  const reduced = useReducedMotion();
  return (
    <motion.button type="button" className="icon-btn" aria-label={label} onClick={onClick} disabled={disabled}
      whileTap={reduced || disabled ? undefined : { scale: 0.94 }}>{children}</motion.button>
  );
}

const VALUE_STEPS = [0.01, 0.1, 0.25, 0.5, 1, 2, 5, 10, 25, 50, 100];
const SCAN_STEPS = [50, 100, 200, 300, 500, 1000, 2000];

function step(list: number[], x: number, dir: 1 | -1): number {
  if (dir > 0) return list.find((v) => v > x + 1e-9) ?? list[list.length - 1];
  return [...list].reverse().find((v) => v < x - 1e-9) ?? list[0];
}

export function Settings() {
  const [s, set] = useSettings();
  usePageTitle("Settings");
  const load = useSummary();
  const scan = load.state === "ready" ? load.data.scan : undefined;
  const [valueText, setValueText] = useState(s.value.toFixed(2));
  const [toast, setToast] = useState(0);
  const [editing, setEditing] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const rv = useRevealGroup<HTMLDivElement>();
  useEffect(() => setValueText(s.value.toFixed(2)), [s.value]);
  useEffect(() => { if (editing) input.current?.select(); }, [editing]);
  const update = (patch: Partial<S>) => { set({ ...s, ...patch }); setToast(Date.now()); };
  const commitValue = () => {
    const v = Number(valueText.replace(/[$,\s]/g, ""));
    if (Number.isFinite(v) && v > 0 && v !== s.value) update({ value: v }); else setValueText(s.value.toFixed(2));
    setEditing(false);
  };
  const isDefault = s.value === DEFAULTS.value && s.maxScanMb === DEFAULTS.maxScanMb && s.onUnchecked === DEFAULTS.onUnchecked;

  return (
    <section className="wrap page">
      <PageHead title="Settings" lede={<>Two numbers drive every quote on this site: what a right answer is worth to you, and
        the most data one query may scan. Changing them re-runs the router and the worth-it verdicts on the <Link to="/ask">Ask</Link> page.
        The logged runs never change.</>} />

      <div ref={rv} className="settings-grid rv">
        <fieldset className="panel field">
          <legend className="label">Value of a right answer</legend>
          <p className="field-help">A richer setup is worth it when each extra right answer costs less than 80% of this.
            The router picks the setup with the highest chance right x this value - est. $.</p>
          <div className="stepper">
            <StepBtn label="Lower the value" onClick={() => update({ value: step(VALUE_STEPS, s.value, -1) })}
              disabled={s.value <= LIMITS.value[0]}>−</StepBtn>
            {/* the value reads as an odometer and becomes the text field in place on click or focus */}
            <label className="stepper-input" data-editing={editing || undefined}>
              <span aria-hidden="true">$</span>
              <span className="stepper-field">
                <input ref={input} inputMode="decimal" aria-label="Value of a right answer in dollars" value={valueText}
                  onChange={(e) => setValueText(e.target.value)} onFocus={() => setEditing(true)}
                  onBlur={commitValue} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
                {!editing && <span className="stepper-odo num" aria-hidden="true"><Odometer value={s.value.toFixed(2)} /></span>}
              </span>
            </label>
            <StepBtn label="Raise the value" onClick={() => update({ value: step(VALUE_STEPS, s.value, 1) })}
              disabled={s.value >= LIMITS.value[1]}>+</StepBtn>
          </div>
          <p className="field-note num">{fmtUsd(LIMITS.value[0])} to {fmtUsd(LIMITS.value[1])}. Default {fmtUsd(DEFAULTS.value)}.</p>
        </fieldset>

        <fieldset className="panel field">
          <legend className="label">Max data scanned per query</legend>
          <p className="field-help">A query whose free BigQuery dry run says it would scan more is not run.
            {scan && <> The largest logged query scans {fmtBytes(scan.max_scan_bytes)}.</>}</p>
          <div className="stepper">
            <StepBtn label="Lower the scan limit" onClick={() => update({ maxScanMb: step(SCAN_STEPS, s.maxScanMb, -1) })}
              disabled={s.maxScanMb <= LIMITS.maxScanMb[0]}>−</StepBtn>
            <output className="stepper-out num" aria-live="polite" aria-label="Scan limit"><Odometer value={fmtBytes(s.maxScanMb * 1e6)} /></output>
            <StepBtn label="Raise the scan limit" onClick={() => update({ maxScanMb: step(SCAN_STEPS, s.maxScanMb, 1) })}
              disabled={s.maxScanMb >= LIMITS.maxScanMb[1]}>+</StepBtn>
          </div>
          <p className="field-note num">{fmtBytes(LIMITS.maxScanMb[0] * 1e6)} to {fmtBytes(LIMITS.maxScanMb[1] * 1e6)}. Default {fmtBytes(DEFAULTS.maxScanMb * 1e6)}.</p>
        </fieldset>

        <fieldset className="panel field">
          <legend className="label">If a query's scan can't be checked</legend>
          <p className="field-help">
            {scan ? <>The dry run still fails for {scan.recheck.still} of {scan.sweep[0]?.runs} logged queries
              ({scan.recheck.still_errors?.join(", ") ?? "unsupported by BigQuery"}). </> : null}
            Blocking is safer; running it anyway can keep a right answer.</p>
          <div className="field-choice">
            <SegmentedControl label="If a query's scan can't be checked" options={CHOICES} value={s.onUnchecked} variant="panel"
              onChange={(v) => v !== s.onUnchecked && update({ onUnchecked: v as S["onUnchecked"] })} />
          </div>
        </fieldset>
      </div>

      <div className="settings-foot">
        {/* reset rolls the values back through the odometers */}
        <button type="button" className="btn-ghost" onClick={() => { set(null); setToast(Date.now()); }} disabled={isDefault}>Reset to defaults</button>
        <span className="label">Saved in this browser</span>
      </div>
      <p className="footnote">Settings stay in this browser (local storage); nothing is sent anywhere. This static site
        replays logged runs and does not run queries. Dollar figures are estimates: tokens x public paid price.</p>
      <Toast text="Ask page updated" stamp={toast} />
    </section>
  );
}
