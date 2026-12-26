import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { approxTokens, clean, countChars, linkHash, MAX_CHARS, offTopic, plain, quoteTyped, readHash, TYPED_HASH, useEstimator, type Estimator, type TypedQuote as Quote } from "../data/estimator";
import { fmtUsd, pyRound } from "../data/policy";
import type { Settings } from "../data/settings";
import { fmtInt } from "../data/summary";
import { Odometer } from "../effects/Odometer";
import { Toast } from "../effects/Toast";
import { TickRule } from "../pages/Home";
import { Loading, Missing } from "./Page";
import { QuoteTable, VerdictTicket } from "./Quote";

/** Pause in typing before the numbers move, and the longer pause before anything is said about the question. */
export const PRICE_MS = 400, SETTLE_MS = 1200;
const pct = (x: number) => `${pyRound(x * 100)}%`;

type State = "empty" | "long" | "short" | "off" | "ok";
function stateOf(text: string, e: Estimator, anyway: boolean): State {
  if (!text) return "empty";
  if (countChars(text) > MAX_CHARS) return "long";
  if (!offTopic(text, e) || anyway) return "ok";
  return approxTokens(text) < 3 ? "short" : "off";
}

/** `value` once it has stayed the same for `ms`; an empty value counts at once. `flush` skips the wait. */
function useSettled(value: string, ms: number): [string, () => void] {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    if (!value) { setSettled(value); return; }
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return [settled, () => setSettled(value)];
}

/** Ask, "Type your own": a price for any question, worked out in the browser. Nothing runs and nothing is sent. */
export function TypedQuote({ settings }: { settings: Settings }) {
  const load = useEstimator();
  if (load.state === "loading") return <Loading what="the price estimator" />;
  if (load.state === "missing") return <Missing file="estimator.json" />;
  return <TypedBody e={load.data} settings={settings} />;
}

function TypedBody({ e, settings }: { e: Estimator; settings: Settings }) {
  const { hash, search } = useLocation();
  const navigate = useNavigate();
  const id = useId();
  const linked = useMemo(() => readHash(hash), [hash]);
  const [text, setText] = useState(linked.text);
  const [anyway, setAnyway] = useState(false);
  const now = clean(text);
  const [priced, priceNow] = useSettled(now, PRICE_MS);
  const [settled, settleNow] = useSettled(now, SETTLE_MS);
  const heading = useRef<HTMLHeadingElement>(null);

  // a share link opened while this page is already open
  const seen = useRef(hash);
  useEffect(() => {
    if (seen.current === hash) return;
    seen.current = hash;
    if (linked.text || linked.problem) { setText(linked.text); setAnyway(false); }
  }, [hash, linked]);

  const type = (t: string) => {
    setText(t);
    if (!t.trim()) setAnyway(false);
    // the address keeps a shared question only until it is edited; typed text is never written there
    if (hash !== TYPED_HASH) { seen.current = TYPED_HASH; navigate({ search, hash: TYPED_HASH }, { replace: true }); }
  };
  const onKey = (ev: KeyboardEvent) => {
    if (ev.key !== "Enter" || ev.nativeEvent.isComposing) return;
    ev.preventDefault(); // one line only: Enter means "price it now"
    priceNow(); settleNow();
  };

  const tooLong = countChars(now) > MAX_CHARS;
  const shown = tooLong || !now ? now : priced;
  const raw = stateOf(shown, e, anyway);
  // while someone is still typing, "can't answer that" would be a guess about half a question
  const state = raw === "off" && settled !== shown ? "short" : raw;
  const quote = useMemo(() => (state === "ok" ? quoteTyped(shown, e, settings.value) : null), [state, shown, e, settings.value]);

  // one message per pause for screen readers; the numbers themselves are not live regions
  const said = useMemo(() => announce(settled, e, anyway, settings.value), [settled, e, anyway, settings.value]);
  const pick = quote?.setups[quote.pick];

  return (
    <div className="typed">
      <div className="typed-panel">
        <div className="typed-ask">
          <label className="label" htmlFor={`${id}-q`}>Your question about the insurance data</label>
          <textarea id={`${id}-q`} rows={3} value={text} maxLength={5000} autoComplete="off" enterKeyHint="done"
            placeholder="How many claims did Ohio members file in 2025?" aria-invalid={tooLong || undefined} aria-describedby={`${id}-n`}
            onChange={(ev) => type(ev.target.value)} onKeyDown={onKey} />
          <div className="typed-tools">
            <span id={`${id}-n`} className="num typed-count" data-over={tooLong || undefined}>{countChars(now)} / {MAX_CHARS} characters</span>
            <CopyLink text={now} disabled={!now || tooLong} />
          </div>
        </div>
        <Readout label="Tokens" value={pick ? fmtInt(pick.total_tokens) : "--"}
          range={pick ? `${fmtInt(pick.tokens_range[0])}–${fmtInt(pick.tokens_range[1])}` : null} />
        <Readout label="Est. $ per 100" value={pick ? fmtUsd(pick.est_usd[0] * 100) : "--"}
          range={pick ? `${fmtUsd(pick.est_usd[1] * 100)}–${fmtUsd(pick.est_usd[2] * 100)}` : null} />
        <p className="typed-for">{pick ? <>Price at the best pick, <b>{pick.name}</b></> : "Price at the best pick"}</p>
        <TickRule tokens={pick?.total_tokens ?? 0} baseline={quote?.setups[0].total_tokens ?? 0} />
      </div>

      <p className="sr-only typed-said" role="status">{said || (!now && linked.problem)}</p>

      {!quote && (state === "off" ? (
        <div className="typed-guard">
          <h2>I don't recognize this as a question about the insurance data.</h2>
          <button type="button" className="btn-ghost" onClick={() => { setAnyway(true); setTimeout(() => heading.current?.focus()); }}>Price it anyway</button>
          <p>This is a simple word check, so it can be wrong.</p>
        </div>
      ) : (
        <p className="empty typed-hint">
          {state === "long" ? `That is ${fmtInt(countChars(now))} characters. Shorten it to ${MAX_CHARS} or fewer to get a price.`
            : state === "short" ? "Keep typing: a full question gets a price."
            : linked.problem ?? "Type a question to see its price at all 8 setups."}
        </p>
      ))}

      <p className="notice">
        <span className="label">Typed: price only</span>
        This is a price, not an answer: nothing runs, and it can't check how much data the query would scan. Accuracy is
        what each setup scored on the {e.setups[0].n} bank questions, where correctly declining a question also counts as right.
      </p>

      {quote && (
        <Priced key="priced" text={shown} quote={quote} e={e} settings={settings} heading={heading} forced={offTopic(shown, e)} />
      )}
    </div>
  );
}

function announce(text: string, e: Estimator, anyway: boolean, value: number): string {
  const state = stateOf(text, e, anyway);
  if (state === "empty" || state === "short") return "";
  if (state === "long") return `Too long: ${fmtInt(countChars(text))} of ${MAX_CHARS} characters. No price.`;
  if (state === "off") return "I don't recognize this as a question about the insurance data. No price shown. Use Price it anyway to see one.";
  const q = quoteTyped(text, e, value), p = q.setups[q.pick];
  return `Priced. Best pick ${p.name}: about ${fmtInt(p.total_tokens)} tokens, est. ${fmtUsd(p.est_usd[0] * 100)} per 100 questions.`;
}

function Readout({ label, value, range }: { label: string; value: string; range: string | null }) {
  return (
    <div className="typed-readout">
      <span className="label">{label}</span>
      <div className="readout">{value === "--" ? value : <Odometer value={value} />}</div>
      <p className="delta">{range ? <>range <b>{range}</b></> : "\u00a0"}</p>
    </div>
  );
}

function Priced({ text, quote, e, settings, heading, forced }: { text: string; quote: Quote; e: Estimator; settings: Settings;
  heading: React.RefObject<HTMLHeadingElement | null>; forced: boolean }) {
  const [sel, setSel] = useState<number | null>(null);
  const i = sel ?? quote.pick, n = e.setups[0].n;
  return (
    <>
      <div className="qcard typed-card">
        <span className="label">Typed question · price only, not run</span>
        <h2 ref={heading} tabIndex={-1} className="qcard-q">{text}</h2>
        {forced && <p className="qcard-meta">Priced anyway: the word check didn't recognize this question.</p>}
        {countChars(text) > e.longest_logged && <p className="qcard-meta">Longer than any question we logged ({e.longest_logged} characters), so treat this price as rough.</p>}
        <p className="qcard-meta">A right answer is worth <b className="num">{fmtUsd(settings.value)}</b> to you. <Link to="/settings" className="btn-link">Change</Link></p>
      </div>
      <div className="quote-wrap">
        <QuoteTable setups={quote.setups} verdicts={quote.verdicts} pick={quote.pick} pickTag="best pick" selected={i} onSelect={setSel}
          watch="typed" accuracyHead={`Measured accuracy, n = ${n}`} caption="Price for your typed question at every setup, with each setup's measured accuracy on the question bank" />
        <VerdictTicket key={i} s={quote.setups[i]} v={quote.verdicts[i]} pickTag={i === quote.pick ? "best pick" : null} value={settings.value} quiet />
      </div>
      <p className="typed-only">This is a price only. It doesn't mean the data can answer the question.</p>
      <p className="typed-why">The best pick is usually the same setup, because accuracy here is a bank average and only the price changes with your question.</p>
      <p className="footnote">Token and est. $ ranges are 80% ranges. On {e.tests.unseen.n / e.setups.length} new questions the typical est. $ error was{" "}
        {pct(e.tests.unseen.usd_mdape)}. Accuracy ranges are 95%. Est. $ = predicted tokens x public paid price; no money was spent.</p>
    </>
  );
}

function CopyLink({ text, disabled }: { text: string; disabled: boolean }) {
  const [stamp, setStamp] = useState(0);
  const [manual, setManual] = useState<string | null>(null);
  useEffect(() => setManual(null), [text]);
  const copy = async () => {
    const url = `${new URL(`${import.meta.env.BASE_URL}ask`, location.origin)}${linkHash(plain(text))}`;
    try { await navigator.clipboard.writeText(url); setManual(null); setStamp(Date.now()); }
    catch { setManual(url); } // clipboard blocked: show the link to copy by hand
  };
  return (
    <>
      <button type="button" className="btn-ghost" disabled={disabled} onClick={copy}>Copy link</button>
      {manual && <label className="typed-manual"><span>Copy this link by hand:</span>
        <input readOnly value={manual} autoFocus onFocus={(ev) => ev.target.select()} /></label>}
      <Toast text="Link copied. It contains your question." stamp={stamp} />
    </>
  );
}
