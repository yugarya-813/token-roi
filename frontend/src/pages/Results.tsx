import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Loading, Missing, PageHead } from "../components/Page";
import { fmtBytes, fmtUsd, pyRound } from "../data/policy";
import { findSetup, setupSlug, showAnswer, useQuestions, type QSetup, type Question } from "../data/questions";
import { fmtInt } from "../data/summary";

const SETUP_SLUGS = ["L0-off", "L0-on", "L1-off", "L1-on", "L2-off", "L2-on", "L3-off", "L3-on"];
const PAGE = 40;

export function Results() {
  const load = useQuestions();
  const [params, setParams] = useSearchParams();
  const qid = params.get("q"), slug = params.get("setup");
  return (
    <section className="wrap page">
      <PageHead title="Results" lede={<>What each logged run actually did: the answer, the SQL the agent wrote, and the real
        tokens and est. cost next to what the pre-flight quote predicted. Every run here is from the logs.</>} />
      {load.state === "loading" ? <Loading what="the logged runs" /> : load.state === "missing" ? <Missing file="questions.json" /> : (
        <>
          <Detail questions={load.data.questions} qid={qid} slug={slug} />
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

function Detail({ questions, qid, slug }: { questions: Question[]; qid: string | null; slug: string | null }) {
  if (!qid) {
    return <p className="empty">Pick a run below, or start on the <Link to="/ask">Ask</Link> page and follow the router's pick here.</p>;
  }
  const q = questions.find((x) => x.id === qid);
  const s = q && findSetup(q, slug);
  if (!q || !s) return <p className="empty">No logged run for {qid} at {slug ?? "that setup"}. Pick one below.</p>;
  const r = s.run;
  const tokIn = within(r.tokens, s.tokens_range[0], s.tokens_range[1]);
  const usdIn = within(r.est_usd, s.est_usd[1], s.est_usd[2]);
  return (
    <article className="result" aria-labelledby="result-title">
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
          <div className="table-scroll tight"><table className="dtable compact">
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
        {r.sql ? <pre className="sql"><code>{r.sql}</code></pre> : <p className="field-note">No SQL: the agent declined or every attempt was rejected.</p>}
      </div>
    </article>
  );
}

type Row = { q: Question; s: QSetup };

function RunTable({ questions, open }: { questions: Question[]; open: (id: string, slug: string) => void }) {
  const [text, setText] = useState("");
  const [setup, setSetup] = useState("all");
  const [ok, setOk] = useState("all");
  const [limit, setLimit] = useState(PAGE);
  const all = useMemo<Row[]>(() => questions.flatMap((q) => q.setups.map((s) => ({ q, s }))), [questions]);
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return all.filter(({ q, s }) => (setup === "all" || setupSlug(s) === setup)
      && (ok === "all" || (ok === "right") === s.run.correct)
      && (!t || q.question.toLowerCase().includes(t) || q.id.toLowerCase() === t));
  }, [all, text, setup, ok]);
  const right = rows.filter((r) => r.s.run.correct).length;
  return (
    <section className="section runs" aria-labelledby="runs-title">
      <h2 id="runs-title" className="h3">All logged runs</h2>
      <div className="filters">
        <label className="search inline">
          <span className="sr-only">Search runs</span>
          <input type="search" value={text} onChange={(e) => { setText(e.target.value); setLimit(PAGE); }} placeholder="Search questions or an id" />
        </label>
        <label className="select"><span className="sr-only">Setup</span>
          <select value={setup} onChange={(e) => { setSetup(e.target.value); setLimit(PAGE); }}>
            <option value="all">Every setup</option>
            {SETUP_SLUGS.map((x) => <option key={x} value={x}>{x.replace("-", " reasoning ")}</option>)}
          </select>
        </label>
        <label className="select"><span className="sr-only">Right or wrong</span>
          <select value={ok} onChange={(e) => { setOk(e.target.value); setLimit(PAGE); }}>
            <option value="all">Right and wrong</option><option value="right">Right only</option><option value="wrong">Wrong only</option>
          </select>
        </label>
      </div>
      <p className="label" aria-live="polite">{fmtInt(rows.length)} runs · {fmtInt(right)} right</p>
      <div className="table-scroll">
        <table className="dtable runs-table">
          <thead><tr><th scope="col">Run</th><th scope="col">Question</th><th scope="col">Setup</th><th scope="col">Result</th>
            <th scope="col" className="r">Tokens</th><th scope="col" className="r">Est. $</th></tr></thead>
          <tbody>
            {rows.slice(0, limit).map(({ q, s }) => (
              <tr key={`${q.id}-${setupSlug(s)}`}>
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
      {rows.length > limit && <button type="button" className="btn-ghost" onClick={() => setLimit(limit + PAGE * 3)}>Show more ({fmtInt(rows.length - limit)} left)</button>}
    </section>
  );
}
