import { motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { fmtUsd, pyRound, type QuoteSetup, type Verdict } from "../data/policy";
import { fmtInt } from "../data/summary";
import { Odometer } from "../effects/Odometer";
import { SPRING, spring } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";
import { Mark } from "./Page";

const pct = (x: number) => `${pyRound(x * 100)}%`;

/** All 8 setups: tokens, est. $, accuracy and verdict. Used by logged and typed quotes on Ask. */
export function QuoteTable({ setups, verdicts, pick, pickTag, selected, onSelect, watch, round, accuracyHead, caption }: {
  setups: (QuoteSetup & { tokens_range: [number, number] })[]; verdicts: (Verdict | null)[]; pick: number | null; pickTag: string;
  selected: number; onSelect: (i: number) => void; watch: string;
  /** flips between "a" and "b" to replay the row stagger; leave out for no stagger */
  round?: "a" | "b"; accuracyHead: string; caption: string;
}) {
  return (
    <div className="table-scroll quote-scroll">
      <PickHighlight index={pick} watch={watch} />
      <table className="dtable quote-table" data-round={round}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr><th scope="col">Setup</th><th scope="col" className="r">Tokens</th><th scope="col" className="r">Est. $ / 100 q</th>
            <th scope="col" className="r">{accuracyHead}</th><th scope="col">vs L0 off</th></tr>
        </thead>
        <tbody>
          {setups.map((s, i) => {
            const v = verdicts[i];
            return (
              <tr key={s.name} data-pick={pick === i || undefined} data-sel={selected === i || undefined} style={{ ["--i" as string]: i }}>
                <th scope="row">
                  <button type="button" className="row-btn" aria-pressed={selected === i} onClick={() => onSelect(i)}>{s.name}</button>
                  {pick === i && <span className="pick-tag">{pickTag}</span>}
                </th>
                <td className="r num"><Odometer value={fmtInt(s.total_tokens)} /><small>{fmtInt(s.tokens_range[0])}–{fmtInt(s.tokens_range[1])}</small></td>
                <td className="r num"><Odometer value={fmtUsd(s.est_usd[0] * 100)} /><small>{fmtUsd(s.est_usd[1] * 100)}–{fmtUsd(s.est_usd[2] * 100)}</small></td>
                <td className="r num"><Odometer value={pct(s.chance_right[0])} /><small>{pct(s.chance_right[1])}–{pct(s.chance_right[2])}</small></td>
                <td>{v ? <span className={`vlabel tone-${v.color}`}>{v.label}</span> : <span className="vlabel tone-base">Baseline</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** One amber highlight behind the quote table that slides (spring) to the picked row. */
function PickHighlight({ index, watch }: { index: number | null; watch: string }) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState<{ y: number; h: number } | null>(null);
  useLayoutEffect(() => {
    const table = ref.current?.parentElement?.querySelector("table");
    if (!table) return;
    const place = () => {
      const row = index == null ? null : table.tBodies[0]?.rows[index];
      setBox(row ? { y: row.offsetTop, h: row.offsetHeight } : null);
    };
    place();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(place);
    ro.observe(table);
    return () => ro.disconnect();
  }, [index, watch]);
  const first = useRef(true);
  const instant = reduced || first.current;
  useEffect(() => { if (box) first.current = false; }, [box]);
  return (
    <motion.div ref={ref} className="pick-glow" aria-hidden="true" initial={false}
      animate={{ y: box?.y ?? 0, scaleY: box?.h ?? 1, opacity: box ? 1 : 0 }}
      transition={instant ? { duration: 0 } : SPRING} />
  );
}

export function VerdictTicket({ s, v, pickTag, value, quiet = false }: { s: QuoteSetup; v: Verdict | null; pickTag: string | null; value: number;
  /** true when something else on the page already announces the result to screen readers */
  quiet?: boolean }) {
  const reduced = useReducedMotion();
  return (
    // the ticket prints in (slide and settle); the stamp lands with a small spring
    <motion.aside className="ticket ticket-side" aria-live={quiet ? undefined : "polite"} aria-label="Verdict"
      initial={reduced ? false : { opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} transition={SPRING}>
      <span className="label">{s.name}{pickTag ? ` · ${pickTag}` : ""}</span>
      {!v ? (
        <>
          <div className="ticket-head tone-base"><Mark color="base" /><span className="ticket-verdict">Baseline fare</span></div>
          <p>L0 without reasoning is the cheapest setup; every other setup is compared with it.</p>
        </>
      ) : (
        <>
          <div className={`ticket-head tone-${v.color}`}><Mark color={v.color} play={s.name} />
            <motion.span className="ticket-verdict stamp" initial={reduced ? false : { scale: 1.06, opacity: 0.4 }}
              animate={{ scale: 1, opacity: 1 }} transition={spring(0.08)}>{v.label}</motion.span></div>
          <p>{v.sentence}</p>
          <div className="ticket-rows">
            <div><span>Value of a right answer</span><b>{fmtUsd(value)}</b></div>
            {v.tokens_per_extra_right != null && <div><span>Tokens per extra right answer</span><b>{fmtInt(v.tokens_per_extra_right)}</b></div>}
          </div>
        </>
      )}
    </motion.aside>
  );
}
