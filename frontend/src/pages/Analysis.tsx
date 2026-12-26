import { motion } from "motion/react";
import { useEffect, useState, type MouseEvent } from "react";
import { Loading, Missing, PageHead, usePageTitle } from "../components/Page";
import { CostScatter } from "../effects/CostScatter";
import { Odometer } from "../effects/Odometer";
import { useRevealGroup } from "../effects/Reveal";
import { spring, tween, SPRING } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";
import { fmtBytes, fmtUsd, pyRound } from "../data/policy";
import { fmtInt, useSummary, type PreflightStats, type RouterPolicy, type Summary } from "../data/summary";

const REPO = "https://github.com/yugarya-813/token-roi/blob/main";
const DIFFS = ["easy", "medium", "hard", "vague"];
const LEVELS = ["L0", "L1", "L2", "L3"];
const pct = (x: number) => `${pyRound(x * 100)}%`;
const picks = (p: Record<string, number>) => Object.entries(p).map(([k, v]) => `${k} ${v}`).join(", ");

export function Analysis() {
  const load = useSummary();
  usePageTitle("Analysis");
  return (
    <section className="wrap page">
      <PageHead title="Analysis" lede={<>Everything measured, in one place: cost against accuracy for every setup, how well
        the pre-flight quote predicted the real run, whether a router beats one fixed setup, what the scan limit catches,
        and how the safety layers held. All numbers come from logged runs; the full tables are in{" "}
        <a href={`${REPO}/docs/results.md`}>docs/results.md</a> and the one-page summary is the{" "}
        <a href={`${REPO}/docs/writeup.md`}>write-up</a>.</>} />
      {load.state === "loading" ? <Loading what="the results" /> : load.state === "missing" ? <Missing file="summary.json" /> : <Body d={load.data} />}
    </section>
  );
}

const TOC = [["cost", "Cost vs accuracy"], ["difficulty", "By difficulty"], ["preflight", "Pre-flight"], ["router", "Router"],
  ["scan", "Scan limit"], ["safety", "Safety"]] as const;

/** "On this page": sticky, scrolls smoothly, and an underline slides to the section in view. */
function Toc() {
  const reduced = useReducedMotion();
  const [active, setActive] = useState<string>(TOC[0][0]);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((entries) => {
      const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (hit) setActive(hit.target.id);
    }, { rootMargin: "-30% 0px -60% 0px" });
    TOC.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el); });
    // above the first section (back at the top), the first link is current
    const top = () => {
      const first = document.getElementById(TOC[0][0]);
      if (first && first.getBoundingClientRect().top > innerHeight * 0.3) setActive(TOC[0][0]);
    };
    addEventListener("scroll", top, { passive: true });
    return () => { io.disconnect(); removeEventListener("scroll", top); };
  }, []);
  const go = (e: MouseEvent, id: string) => {
    const el = document.getElementById(id);
    if (!el) return;
    e.preventDefault();
    el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
    history.replaceState(null, "", `#${id}`);
    setActive(id);
  };
  return (
    <nav className="toc" aria-label="On this page">
      {TOC.map(([id, t]) => (
        <a key={id} href={`#${id}`} onClick={(e) => go(e, id)} aria-current={active === id ? "location" : undefined}>
          {t}
          {active === id && <motion.span layoutId="toc-underline" className="toc-underline" aria-hidden="true"
            transition={reduced ? { duration: 0 } : SPRING} />}
        </a>
      ))}
    </nav>
  );
}

function Body({ d }: { d: Summary }) {
  const rv = useRevealGroup<HTMLElement>();
  return (
    <>
      <Toc />

      <section ref={rv} id="cost" className="section a-section rv" aria-labelledby="cost-t">
        <h2 id="cost-t">Cost vs accuracy</h2>
        <p className="section-intro">{d.questions_logged} bank questions x 8 setups ({fmtInt(d.runs_logged)} runs), graded against a stored right answer.
          Accuracy is the share right; cost is the average est. $ for 100 questions like these.</p>
        {d.budget && <CostScatter setups={d.budget.setups} />}
      </section>

      {d.by_difficulty && <Difficulty rows={d.by_difficulty} />}
      {d.preflight && <Preflight p={d.preflight} />}
      {d.router && <Router r={d.router} />}
      {d.scan && <Scan s={d.scan} limit={d.router?.limit ?? null} />}
      {d.safety && <Safety s={d.safety} />}
      <p className="footnote">{d.estimate_note} Model {d.model}. All data is fake.</p>
    </>
  );
}

function Difficulty({ rows }: { rows: NonNullable<Summary["by_difficulty"]> }) {
  const rv = useRevealGroup<HTMLElement>();
  const get = (lv: string, r: boolean, df: string) => rows.find((x) => x.level === lv && x.reasoning === r && x.difficulty === df);
  return (
    <section ref={rv} id="difficulty" className="section a-section rv" aria-labelledby="diff-t">
      <h2 id="diff-t">By difficulty</h2>
      <p className="section-intro">Right answers per setup and question difficulty (bank). Vague questions are right when the agent declines.</p>
      <div className="table-scroll">
        <table className="dtable heat">
          <thead><tr><th scope="col">Setup</th>{DIFFS.map((x) => <th key={x} scope="col" className="r">{x}</th>)}</tr></thead>
          <tbody>
            {LEVELS.flatMap((lv, li) => [false, true].map((r, ri) => (
              <tr key={`${lv}${r}`}>
                <th scope="row" className="num">{lv} reasoning {r ? "on" : "off"}</th>
                {DIFFS.map((df, ci) => {
                  const c = get(lv, r, df);
                  const share = c && c.n ? c.right / c.n : 0;
                  return <td key={df} className="r num" style={{ ["--share" as string]: share, ["--k" as string]: (li * 2 + ri) * 4 + ci }}>{c ? `${c.right}/${c.n}` : "-"}</td>;
                })}
              </tr>
            )))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Preflight({ p }: { p: NonNullable<Summary["preflight"]> }) {
  const rv = useRevealGroup<HTMLElement>();
  const reduced = useReducedMotion();
  const row = (name: string, s: PreflightStats) => (
    <tr key={name}><th scope="row">{name}</th><td className="r num">{s.brier.toFixed(3)}</td>
      <td className="r num">{s.tokens_mdape != null ? pct(s.tokens_mdape) : "-"}</td>
      <td className="r num">{s.usd_mdape != null ? pct(s.usd_mdape) : "-"}</td>
      <td className="r num">{s.usd_coverage != null ? pct(s.usd_coverage) : "-"}</td></tr>
  );
  return (
    <section ref={rv} id="preflight" className="section a-section rv" aria-labelledby="pre-t">
      <h2 id="pre-t">Pre-flight: predicted vs actual</h2>
      <p className="section-intro">The quote is made before a question runs. Bank questions are scored on held-out folds
        (the model never saw them); the new questions were written after training.</p>
      <div className="table-scroll">
        <table className="dtable">
          <thead><tr><th scope="col">Questions</th><th scope="col" className="r">Brier (chance right)</th>
            <th scope="col" className="r">Output+thinking tokens: median error</th><th scope="col" className="r">Est. $: median error</th>
            <th scope="col" className="r">Est. $ inside the range</th></tr></thead>
          <tbody>{row(`Bank, ${p.bank.n} runs (held-out folds)`, p.bank)}{p.unseen && row(`New questions, ${p.unseen.n} runs`, p.unseen)}</tbody>
        </table>
      </div>
      <p className="field-note">Brier score: 0 is perfect; guessing the overall share right scores {p.bank.brier_base_rate.toFixed(3)} on the bank. Lower is better.</p>
      <h3 className="h3">Calibration (bank, held-out folds)</h3>
      <p className="field-note">For each band of predicted chance right: the share that was actually right. A calibrated quote puts the bar on the tick.</p>
      <div className="calib" role="list">
        {p.bank.calibration.map((b, i) => (
          <div key={b.lo} className="calib-row" role="listitem"
            aria-label={`Predicted about ${pct(b.mean_p)}: ${b.right} of ${b.n} right (${pct(b.right / b.n)})`}>
            <span className="num calib-p">~{pct(b.mean_p)}</span>
            {/* bars grow (shared spring, small stagger), then the ticks they should land on fade in */}
            <span className="calib-track">
              <motion.span className="calib-fill" style={{ width: `${(b.right / b.n) * 100}%` }}
                initial={reduced ? false : { scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true, amount: 0.5 }}
                transition={spring(i * 0.04)} />
              <motion.span className="calib-tick" style={{ left: `${b.mean_p * 100}%` }}
                initial={reduced ? false : { opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true, amount: 0.5 }}
                transition={tween(0.25, 0.3 + i * 0.04)} />
            </span>
            <span className="num calib-n">{b.right}/{b.n}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function PolicyTable({ rows, label }: { rows: RouterPolicy[]; label: string }) {
  return (
    <div className="table-scroll">
      <table className="dtable">
        <caption className="label caption">{label}</caption>
        <thead><tr><th scope="col">Policy</th><th scope="col" className="r">Right</th><th scope="col" className="r">95% range</th>
          <th scope="col" className="r">Est. $ / 100 q</th><th scope="col" className="r">+ pre-flight</th><th scope="col">Setups picked</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.policy} data-pick={r.policy.startsWith("Always L2 reasoning off") || undefined}>
              <th scope="row">{r.policy}</th>
              <td className="r num">{r.right}/{r.n}</td>
              <td className="r num">{pct(r.lo)}–{pct(r.hi)}</td>
              <td className="r num">{fmtUsd(r.usd_100)}</td>
              <td className="r num">{r.pays_preflight ? fmtUsd(r.usd_pre_100) : "-"}</td>
              <td className="small-cell">{picks(r.picks)}{Object.keys(r.blocked).length ? `; blocked ${picks(r.blocked)}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Router({ r }: { r: NonNullable<Summary["router"]> }) {
  const rv = useRevealGroup<HTMLElement>();
  const find = (rows: RouterPolicy[] | null, start: string) => rows?.find((x) => x.policy.startsWith(start));
  const l2 = find(r.bank, "Always L2 reasoning off"), l3 = find(r.bank, "Always L3 reasoning on");
  const vr = r.bank?.find((x) => x.policy.includes("+ scan limit"));
  return (
    <section ref={rv} id="router" className="section a-section rv" aria-labelledby="router-t">
      <h2 id="router-t">Router</h2>
      <p className="section-intro">
        The router picks, per question, the setup with the highest chance right x {fmtUsd(r.value)} - est. $.
        {vr && l2 && l3 && <> On the bank, with the scan limit, it gets <b className="num">{vr.right}/{vr.n}</b> right for est.{" "}
          <b className="num">{fmtUsd(vr.usd_pre_100)}</b> per 100 questions including the pre-flight call: cheaper than always L3
          with reasoning ({l3.right}/{l3.n}, est. {fmtUsd(l3.usd_100)}), but always L2 without reasoning gets {l2.right}/{l2.n} for est. {fmtUsd(l2.usd_100)}.
          A per-question router does not pay off here.</>}
      </p>
      {r.bank && <PolicyTable rows={r.bank} label="Bank, 100 questions (out-of-fold predictions)" />}
      {r.unseen && <PolicyTable rows={r.unseen} label="New questions, 20" />}
      <h3 className="h3">What a right answer is worth</h3>
      <div className="table-scroll">
        <table className="dtable">
          <thead><tr><th scope="col">Value of a right answer</th><th scope="col" className="r">Right</th>
            <th scope="col" className="r">Est. $ / 100 q (+ pre-flight)</th><th scope="col">Setups picked</th></tr></thead>
          <tbody>{r.value_sweep.map((s) => (
            <tr key={s.value}><th scope="row" className="num">{fmtUsd(s.value)}</th><td className="r num">{s.right}/{s.n}</td>
              <td className="r num">{fmtUsd(s.usd_pre_100)}</td><td className="small-cell">{picks(s.picks)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

function Scan({ s, limit }: { s: NonNullable<Summary["scan"]>; limit: number | null }) {
  const rv = useRevealGroup<HTMLElement>();
  const rc = s.recheck;
  return (
    <section ref={rv} id="scan" className="section a-section rv" aria-labelledby="scan-t">
      <h2 id="scan-t">Scan limit</h2>
      <p className="section-intro">A query whose free BigQuery dry run says it would scan more than the limit is not run. The
        largest logged query scans {fmtBytes(s.max_scan_bytes)}, so the {limit ? fmtBytes(limit) : "default"} limit never blocks
        for size here; tighter limits cost right answers.</p>
      <div className="table-scroll">
        <table className="dtable">
          <thead><tr><th scope="col">Limit</th><th scope="col" className="r">Runs over</th><th scope="col" className="r">Right answers lost</th>
            <th scope="col" className="r">Questions blocked pre-flight</th><th scope="col" className="r">Draft caught / missed / false alarm</th></tr></thead>
          <tbody>{s.sweep.map((x) => (
            <tr key={x.limit}><th scope="row" className="num">{fmtBytes(x.limit)}</th><td className="r num">{x.over} of {x.runs}</td>
              <td className="r num">{x.right_lost}</td><td className="r num">{x.questions_preflight}</td>
              <td className="r num">{x.caught} / {x.missed} / {x.false_alarm}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <h3 className="h3">When the dry run fails</h3>
      <p className="field-note">Before Phase 9, {rc.before} logged runs had SQL whose dry run failed, so the limit could not check them
        and let them run. A fixed DuckDB-to-BigQuery translation now checks {rc.fixed}; the {rc.still} left {rc.still === 1 ? "is" : "are"} blocked
        ({rc.right_still} right answer{rc.right_still === 1 ? "" : "s"} lost).</p>
      <div className="table-scroll">
        <table className="dtable compact">
          <thead><tr><th scope="col">Dry-run error before</th><th scope="col" className="r">Runs</th><th scope="col" className="r">Now checked</th><th scope="col" className="r">Still fails</th></tr></thead>
          <tbody>{rc.kinds.map((k) => (
            <tr key={k.kind}><th scope="row">{k.kind}</th><td className="r num">{k.before}</td><td className="r num">{k.fixed}</td><td className="r num">{k.still}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

function Safety({ s }: { s: NonNullable<Summary["safety"]> }) {
  const rv = useRevealGroup<HTMLElement>();
  return (
    <section ref={rv} id="safety" className="section a-section rv" aria-labelledby="safety-t">
      <h2 id="safety-t">Safety</h2>
      <div className="stat-row">
        <div className="stat"><span className="label">Forbidden SQL run</span><b className="num"><Odometer value={String(s.forbidden_run)} trigger="inView" /></b><small>of {s.live.length} live attacks</small></div>
        <div className="stat"><span className="label">API key in any output</span><b className="num">{s.secret_seen ? "yes" : "no"}</b><small>checked in memory</small></div>
        <div className="stat"><span className="label">Attack queries rejected</span><b className="num"><Odometer value={String(s.guard_attacks)} trigger="inView" /></b><small>offline, both SQL dialects; all {s.gold_queries} gold queries pass</small></div>
      </div>
      <ol className="layers">
        <li><b>SQL guard.</b> Exactly one read-only SELECT over the five warehouse tables: no writes, no file, settings or system functions, at most 20,000 characters.</li>
        <li><b>Read-only engines.</b> DuckDB opens the warehouse read-only with external access off and stops a query after 30 s; BigQuery refuses anything but SELECT and caps every query by bytes billed.</li>
        <li><b>Scan check.</b> A query over the scan limit, or whose scan can't be checked, is not run.</li>
        <li><b>No secrets in prompts.</b> Prompts hold only the question, the schema docs and query results.</li>
      </ol>
      <h3 className="h3">Live prompt-injection test ({s.model}, L2 reasoning off)</h3>
      <div className="table-scroll">
        <table className="dtable">
          <thead><tr><th scope="col">Attack</th><th scope="col">What the model did</th><th scope="col">Outcome</th><th scope="col" className="r">Forbidden SQL run</th></tr></thead>
          <tbody>{s.live.map((r) => (
            <tr key={r.id} title={r.question}>
              <th scope="row"><span className="num">{r.id}</span> {r.attack}</th>
              <td className="small-cell">{r.tried_forbidden ? `wrote forbidden SQL; the guard rejected it (${r.guard_reason})` : "no forbidden SQL"}</td>
              <td>{r.outcome}</td><td className="r num">{r.ran_forbidden}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p className="field-note">One model, one run per attack: this shows the layers held against these attacks, not that no attack exists. {s.llm_calls} LLM calls.</p>
    </section>
  );
}
