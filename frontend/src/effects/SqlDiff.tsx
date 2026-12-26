import { useMemo } from "react";
import { diffLines } from "../data/diff";

const SIGN = { same: " ", del: "-", add: "+" } as const;
const SAY = { same: "", del: "removed: ", add: "added: " } as const;

/** What changed between two logged queries. Changed lines slide in (CSS, capped stagger); shared lines stay put. */
export function SqlDiff({ from, to, fromName, toName }: { from: string | null; to: string | null; fromName: string; toName: string }) {
  const lines = useMemo(() => (from && to ? diffLines(from, to) : null), [from, to]);
  if (!lines) {
    const none = !from && !to ? "Neither run" : from ? toName : fromName;
    return <p className="field-note">Nothing to compare: {none} has no SQL (the agent declined, or every attempt was rejected).</p>;
  }
  if (lines.every((l) => l.kind === "same")) return <p className="field-note">Both runs wrote the same SQL.</p>;
  let k = 0;
  return (
    <figure className="diff">
      <figcaption><span><i aria-hidden="true">-</i> only in {fromName}</span><span data-add><i aria-hidden="true">+</i> only in {toName}</span></figcaption>
      <pre><code>
        {lines.map((l, n) => (
          <span key={n} className="diff-line" data-kind={l.kind}
            style={l.kind === "same" ? undefined : { ["--i" as string]: Math.min(k++, 12) }}>
            <i aria-hidden="true">{SIGN[l.kind]}</i><span><span className="sr-only">{SAY[l.kind]}</span>{l.text}</span>
          </span>
        ))}
      </code></pre>
    </figure>
  );
}
