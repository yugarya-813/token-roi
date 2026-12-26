import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";
import { Link, useSearchParams } from "react-router-dom";
import { CompareBars } from "../effects/CompareBars";
import { SqlDiff } from "../effects/SqlDiff";
import { useRevealGroup } from "../effects/Reveal";
import { SegmentedControl } from "../effects/SegmentedControl";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";
import { Loading, Missing, PageHead, usePageTitle } from "../components/Page";
import { choose, fmtBytes, fmtUsd, pyRound } from "../data/policy";
import { findSetup, setupSlug, showAnswer, slugName, useQuestions, type QSetup, type Question } from "../data/questions";
import { compareTarget, RULES } from "../data/diff";
import { limitBytes, useSettings, type Settings } from "../data/settings";
import { fmtInt } from "../data/summary";

const OK_OPTIONS = [{ value: "all", label: "All" }, { value: "right", label: "Right" }, { value: "wrong", label: "Wrong" }];
const SETUP_SLUGS = ["L0-off", "L0-on", "L1-off", "L1-on", "L2-off", "L2-on", "L3-off", "L3-on"];
const PAGE = 40;
const DEFAULT_Q = "Q008";

/** With no run in the URL, open Q008 at the router's pick for the current settings. */
function defaultRun(questions: Question[], settings: Settings): { q: string; setup: string } | null {
  const q = questions.find((x) => x.id === DEFAULT_Q) ?? questions[0];
  if (!q) return null;
  const c = choose(q.setups, settings.value, limitBytes(settings), q.draft_scan_bytes);
  return { q: q.id, setup: setupSlug(q.setups[c.pickIndex ?? 0]) };
}

export function Results() {
  const load = useQuestions();
  const [params, setParams] = useSearchParams();
  const [settings] = useSettings();
  const ready = load.state === "ready" ? load.data.questions : null;
  const def = useMemo(() => (ready ? defaultRun(ready, settings) : null), [ready, settings]);
  const qid = params.get("q") ?? def?.q ?? null;
  const slug = params.get("q") ? params.get("setup") : def?.setup ?? null;
  useEffect(() => {
    if (!params.get("q") && def) setParams({ q: def.q, setup: def.setup }, { replace: true });
  }, [params, def, setParams]);
  usePageTitle(qid && slug ? `Results ${qid}, ${slugName(slug)}` : "Results");
  return (
    <section className="wrap page">
      <PageHead title="Results" lede={<>What each logged run actually did: the answer, the SQL the agent wrote, and the real
        tokens and est. cost next to what the pre-flight quote predicted. Every run here is from the logs.</>} />
      {load.state === "loading" ? <Loading what="the logged runs" /> : load.state === "missing" ? <Missing file="questions.json" /> : (
        <>
          <Detail questions={load.data.questions} qid={qid} slug={slug} vs={params.get("vs")}
            onCompare={(v) => qid && slug && setParams({ q: qid, setup: slug, vs: v }, { replace: true })} />
          <RunTable questions={load.data.questions} open={(id, s) => {
            setParams({ q: id, setup: s });
            window.scrollTo({ top: 0 });
          }} />
        </>
      )}
    </section>
  );
}

function within(x: number, lo: number, hi: number) { return x >= lo && x <= hi; }

function Detail({ questions, qid, slug, vs, onCompare }: { questions: Question[]; qid: string | null; slug: string | null;
  vs: string | null; onCompare: (slug: string) => void }) {
  const reduced = useReducedMotion();
  if (!qid) return null;
  const q = questions.find((x) => x.id === qid);
  const s = q && findSetup(q, slug);
  if (!q || !s) return <p className="empty">No logged run for {qid} at {slug ?? "that setup"}. Pick one below.</p>;
  const r = s.run;
  const tokIn = within(r.tokens, s.tokens_range[0], s.tokens_range[1]);
  const usdIn = within(r.est_usd, s.est_usd[1], s.est_usd[2]);
  return (
    // opening a run unrolls its detail from the top (clip-path), keyed on the run so it replays
    <motion.article key={`${q.id}-${slug}`} className="result" aria-labelledby="result-title"
      initial={reduced ? false : { opacity: 0, clipPath: "inset(0 0 100% 0)" }}
      animate={{ opacity: 1, clipPath: "inset(0 0 0% 0)" }} transition={tween(0.35)}>
      <div className="qcard">
        <span className="label">{q.id} · {s.name} · {q.difficulty} · {q.set === "bank" ? "question bank" : "new question"}</span>
        <h2 id="result-title" className="qcard-q">{q.question}</h2>
      </div>
      <div className="result-grid">
        <div className="panel answer-panel">
          <span className="label">Answer</span>
          <p className={`answer ${r.correct ? "tone-green-h" : "tone-red-h"}`}>{r.correct ? "Right" : "Wrong"}</p>
          <dl className="kv">
            <div><dt>Agent's answer</dt><dd className="num">{showAnswer(r.answer)}</dd></div>
            <div><dt>Stored right answer</dt><dd className="num">{q.gold_answer ? showAnswer(q.gold_answer) : "none (vague: declining is right)"}</dd></div>
            <div><dt>LLM calls</dt><dd className="num">{r.llm_calls}{r.sql_retries ? ` (${r.sql_retries} SQL retr${r.sql_retries === 1 ? "y" : "ies"})` : ""}</dd></div>
            <div><dt>Data scanned (dry run)</dt><dd className="num">{r.scan_bytes != null ? fmtBytes(r.scan_bytes) : r.unchecked ? "could not be checked" : "none"}</dd></div>
          </dl>
          {r.error && <p className="error-line"><span className="label">Error</span><code>{r.error}</code></p>}
        </div>
        <div className="panel">
          <span className="label">Actual vs predicted</span>
          <div className="cmp-pair">
            <CompareBars label="Tokens" predicted={s.total_tokens} lo={s.tokens_range[0]} hi={s.tokens_range[1]} actual={r.tokens}
              fmt={(x) => fmtInt(x)} inRange={tokIn} />
            <CompareBars label="Est. $" predicted={s.est_usd[0]} lo={s.est_usd[1]} hi={s.est_usd[2]} actual={r.est_usd}
              fmt={fmtUsd} inRange={usdIn} />
          </div>
          <div className="table-scroll tight"><table className="dtable compact small-table">
            <thead><tr><th scope="col" /><th scope="col" className="r">Predicted</th><th scope="col" className="r">Actual</th><th scope="col">In range?</th></tr></thead>
            <tbody>
              <tr><th scope="row">Tokens</th>
                <td className="r num">{fmtInt(s.total_tokens)}<small>{fmtInt(s.tokens_range[0])}–{fmtInt(s.tokens_range[1])}</small></td>
                <td className="r num">{fmtInt(r.tokens)}</td><td>{tokIn ? "yes" : "no"}</td></tr>
              <tr><th scope="row">Est. $</th>
                <td className="r num">{fmtUsd(s.est_usd[0])}<small>{fmtUsd(s.est_usd[1])}–{fmtUsd(s.est_usd[2])}</small></td>
                <td className="r num">{fmtUsd(r.est_usd)}</td><td>{usdIn ? "yes" : "no"}</td></tr>
              <tr><th scope="row">Chance right</th>
                <td className="r num">{pyRound(s.chance_right[0] * 100)}%<small>{pyRound(s.chance_right[1] * 100)}–{pyRound(s.chance_right[2] * 100)}%</small></td>
                <td className="r num">{r.correct ? "right" : "wrong"}</td><td>-</td></tr>
            </tbody>
          </table></div>
          <p className="field-note">Prediction: {q.prediction === "held-out fold" ? "held-out fold, made without seeing this question" : "saved model, which never saw this question"}. Est. $ = tokens x public paid price.</p>
          <Link className="btn-link" to={`/ask?q=${q.id}`}>See this question's full quote</Link>
        </div>
      </div>
      <div className="panel sql-panel">
        <span className="label">SQL the agent ran{r.sql ? "" : " (none)"}</span>
        {r.sql ? <motion.pre className="sql" initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }}
          transition={tween(DUR.slow, 0.15)}><code>{r.sql}</code></motion.pre> : <p className="field-note">No SQL: the agent declined or every attempt was rejected.</p>}
      </div>
      <Compare q={q} s={s} vs={vs} onCompare={onCompare} />
    </motion.article>
  );
}

/** The same question at another setup: both answers, what changed in the SQL, and the rules it tests. */
function Compare({ q, s, vs, onCompare }: { q: Question; s: QSetup; vs: string | null; onCompare: (slug: string) => void }) {
  const picked = findSetup(q, vs);
  const other = picked && picked !== s ? picked : compareTarget(q.setups, s);
  const rules = q.traps.map((t) => RULES[t]).filter(Boolean);
  const mark = (x: QSetup) => (x.run.correct ? "Right" : "Wrong");
  return (
    <section className="panel compare" aria-labelledby="compare-title">
      <div className="compare-head">
        <h3 id="compare-title" className="compare-title">What changed</h3>
        <label className="select"><span>Compare with</span>
          <select value={setupSlug(other)} onChange={(e) => onCompare(e.target.value)}>
            {q.setups.filter((x) => x !== s).map((x) => (
              <option key={x.name} value={setupSlug(x)}>{x.name} ({mark(x).toLowerCase()})</option>
            ))}
          </select>
        </label>
      </div>
      <dl className="compare-runs">
        {[other, s].map((x, i) => (
          <div key={i}>
            <dt>{i ? "This run" : "Compared with"}: {x.name}</dt>
            <dd><b data-right={x.run.correct || undefined}>{mark(x)}</b> <span className="num">{showAnswer(x.run.answer)}</span></dd>
            <dd className="num compare-cost">{fmtInt(x.run.tokens)} tokens · est. {fmtUsd(x.run.est_usd)}</dd>
          </div>
        ))}
      </dl>
      {rules.length > 0 && (
        <div className="compare-rules">
          <p>To get this right, the SQL has to follow {rules.length === 1 ? "this rule" : "these rules"}. L2 and L3 prompts spell the rules out; L0 and L1 prompts don't.</p>
          <ul>{rules.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}
      <SqlDiff key={`${setupSlug(other)}-${setupSlug(s)}`} from={other.run.sql} to={s.run.sql} fromName={other.name} toName={s.name} />
    </section>
  );
}

type Row = { q: Question; s: QSetup };

function RunTable({ questions, open }: { questions: Question[]; open: (id: string, slug: string) => void }) {
  const [text, setText] = useState("");
  const [setup, setSetup] = useState("all");
  const [ok, setOk] = useState("all");
  const [limit, setLimit] = useState(PAGE);
  // rows from `start` on are new: only they stagger in (capped), so "Show more" never replays old rows
  const [start, setStart] = useState(0);
  const rv = useRevealGroup<HTMLElement>();
  const all = useMemo<Row[]>(() => questions.flatMap((q) => q.setups.map((s) => ({ q, s }))), [questions]);
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return all.filter(({ q, s }) => (setup === "all" || setupSlug(s) === setup)
      && (ok === "all" || (ok === "right") === s.run.correct)
      && (!t || q.question.toLowerCase().includes(t) || q.id.toLowerCase() === t));
  }, [all, text, setup, ok]);
  const right = rows.filter((r) => r.s.run.correct).length;
  return (
    <section ref={rv} className="section runs rv" aria-labelledby="runs-title">
      <h2 id="runs-title" className="h3">All logged runs</h2>
      <div className="filters">
        <label className="search inline">
          <span className="sr-only">Search runs</span>
          <input type="search" value={text} onChange={(e) => { setText(e.target.value); setLimit(PAGE); setStart(0); }} placeholder="Search questions or an id" />
        </label>
        <label className="select"><span className="sr-only">Setup</span>
          <select value={setup} onChange={(e) => { setSetup(e.target.value); setLimit(PAGE); setStart(0); }}>
            <option value="all">Every setup</option>
            {SETUP_SLUGS.map((x) => <option key={x} value={x}>{x.replace("-", " reasoning ")}</option>)}
          </select>
        </label>
        <SegmentedControl label="Right or wrong" options={OK_OPTIONS} value={ok} variant="ground"
          onChange={(v) => { setOk(v); setLimit(PAGE); setStart(0); }} />
      </div>
      <p className="label" aria-live="polite">{fmtInt(rows.length)} runs · {fmtInt(right)} right</p>
      <div className="table-scroll">
        <table className="dtable runs-table">
          <thead><tr><th scope="col">Run</th><th scope="col">Question</th><th scope="col">Setup</th><th scope="col">Result</th>
            <th scope="col" className="r">Tokens</th><th scope="col" className="r">Est. $</th></tr></thead>
          <tbody key={`${setup}|${ok}`} className="rows-in">
            {rows.slice(0, limit).map(({ q, s }, idx) => (
              <tr key={`${q.id}-${setupSlug(s)}`} style={{ ["--i" as string]: Math.max(0, Math.min(idx - start, 12)) }}>
                <td><button type="button" className="row-btn num" onClick={() => open(q.id, setupSlug(s))}
                  aria-label={`Open ${q.id} at ${s.name}`}>{q.id}</button></td>
                <td className="q-cell">{q.question}</td>
                <td className="num nowrap">{s.name}</td>
                <td><span className={`vlabel ${s.run.correct ? "tone-green" : "tone-red"}`}>{s.run.correct ? "Right" : "Wrong"}</span></td>
                <td className="r num">{fmtInt(s.run.tokens)}</td>
                <td className="r num">{fmtUsd(s.run.est_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > limit && <button type="button" className="btn-ghost" onClick={() => { setStart(limit); setLimit(limit + PAGE * 3); }}>Show more ({fmtInt(rows.length - limit)} left)</button>}
    </section>
  );
}
