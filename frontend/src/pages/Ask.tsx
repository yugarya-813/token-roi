import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Loading, Mark, Missing, PageHead, SettingsLine } from "../components/Page";
import { choose, fmtBytes, fmtUsd, pyRound, quoteVerdicts, runCheck, type Verdict } from "../data/policy";
import { setupSlug, showAnswer, useQuestions, type QSetup, type Question } from "../data/questions";
import { limitBytes, useSettings, type Settings } from "../data/settings";
import { fmtInt } from "../data/summary";

const SETS = [["all", "All"], ["bank", "Bank"], ["unseen", "New"]] as const;
const DIFFS = ["all", "easy", "medium", "hard", "vague"];
const pct = (x: number) => `${pyRound(x * 100)}%`;

export function Ask() {
  const load = useQuestions();
  const [settings] = useSettings();
  const [params, setParams] = useSearchParams();
  const qid = params.get("q") ?? "Q008";
  return (
    <section className="wrap page">
      <PageHead title="Ask" lede={<>Pick a question and read its fare before it runs: predicted tokens, est. cost and chance
        right for all 8 setups, the worth-it verdict, the router's pick and the scan check. Then see what that run actually did.</>}>
        <p className="notice">
          <span className="label">Static site</span>
          This site has no backend and no API key, so it can't run new questions. Pick one of the 120 logged questions;
          its quote and result are replayed from the logs. To ask your own, run <code>python -m router.run "your question" --run</code> locally.
        </p>
      </PageHead>
      {load.state === "loading" ? <Loading what="the logged questions" /> : load.state === "missing" ? <Missing file="questions.json" /> : (
        <AskBody questions={load.data.questions} qid={qid} settings={settings} draftCost={load.data.draft_cost_usd}
          onPick={(id) => setParams({ q: id }, { replace: false })} />
      )}
    </section>
  );
}

function AskBody({ questions, qid, settings, draftCost, onPick }: { questions: Question[]; qid: string; settings: Settings;
  draftCost: number; onPick: (id: string) => void }) {
  const q = questions.find((x) => x.id === qid) ?? questions[0];
  return (
    <div className="ask-grid">
      <Picker questions={questions} selected={q.id} onPick={onPick} />
      <div className="ask-main">
        <QuestionCard q={q} />
        <SettingsLine s={settings} />
        <Quote key={q.id} q={q} settings={settings} draftCost={draftCost} />
      </div>
    </div>
  );
}

function Picker({ questions, selected, onPick }: { questions: Question[]; selected: string; onPick: (id: string) => void }) {
  const [text, setText] = useState("");
  const [set, setSet] = useState<string>("all");
  const [diff, setDiff] = useState("all");
  const shown = useMemo(() => {
    const t = text.trim().toLowerCase();
    return questions.filter((x) => (set === "all" || x.set === set) && (diff === "all" || x.difficulty === diff)
      && (!t || x.question.toLowerCase().includes(t) || x.id.toLowerCase() === t));
  }, [questions, text, set, diff]);
  return (
    <aside className="picker" aria-label="Logged questions">
      <label className="search">
        <span className="label">Search {questions.length} logged questions</span>
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="payout, Texas, Q086…" />
      </label>
      <div className="filters">
        <div className="choice small" role="radiogroup" aria-label="Question set">
          {SETS.map(([k, label]) => (
            <button key={k} type="button" role="radio" aria-checked={set === k} className="choice-btn"
              data-active={set === k || undefined} onClick={() => setSet(k)}>{label}</button>
          ))}
        </div>
        <label className="select">
          <span className="sr-only">Difficulty</span>
          <select value={diff} onChange={(e) => setDiff(e.target.value)}>
            {DIFFS.map((d) => <option key={d} value={d}>{d === "all" ? "Any difficulty" : d}</option>)}
          </select>
        </label>
      </div>
      <p className="label picker-count" aria-live="polite">{shown.length} shown</p>
      <ul className="picker-list">
        {shown.map((x) => (
          <li key={x.id}>
            <button type="button" className="picker-item" aria-current={x.id === selected || undefined} onClick={() => onPick(x.id)}>
              <span className="num picker-id">{x.id}</span>
              <span className="picker-q">{x.question}</span>
              <span className="picker-meta">{x.difficulty}{x.set === "unseen" ? " · new" : ""}</span>
            </button>
          </li>
        ))}
        {!shown.length && <li className="field-note">No logged question matches.</li>}
      </ul>
    </aside>
  );
}

function QuestionCard({ q }: { q: Question }) {
  return (
    <div className="qcard">
      <span className="label">{q.id} · {q.difficulty} · {q.set === "bank" ? "question bank" : "new question, written after training"}</span>
      <h2 className="qcard-q">{q.question}</h2>
      <p className="qcard-meta">
        {q.prediction === "held-out fold"
          ? "Prediction made without seeing this question (held-out fold of the pre-flight model)."
          : "Prediction from the saved pre-flight model, which never saw this question."}
        {q.gold_answer ? <> Stored right answer: <b className="num">{showAnswer(q.gold_answer)}</b>.</> : " No stored answer (vague question: the right move is to decline)."}
      </p>
    </div>
  );
}

function Quote({ q, settings, draftCost }: { q: Question; settings: Settings; draftCost: number }) {
  const limit = limitBytes(settings);
  const choice = choose(q.setups, settings.value, limit, q.draft_scan_bytes);
  const verdicts = quoteVerdicts(q.setups, settings.value);
  const [sel, setSel] = useState<number | null>(null);
  const shownIdx = sel ?? choice.pickIndex ?? 0;
  const shown = q.setups[shownIdx];
  return (
    <>
      <div className="quote-wrap">
        <div className="table-scroll">
          <table className="dtable quote-table">
            <caption className="sr-only">Pre-flight quote for {q.id}: every setup, predicted before running</caption>
            <thead>
              <tr><th scope="col">Setup</th><th scope="col" className="r">Tokens</th><th scope="col" className="r">Est. $ / 100 q</th>
                <th scope="col" className="r">Chance right</th><th scope="col">vs L0 off</th></tr>
            </thead>
            <tbody>
              {q.setups.map((s, i) => {
                const v = verdicts[i];
                return (
                  <tr key={s.name} data-pick={choice.pickIndex === i || undefined} data-sel={shownIdx === i || undefined}>
                    <th scope="row">
                      <button type="button" className="row-btn" aria-pressed={shownIdx === i} onClick={() => setSel(i)}>
                        {s.name}{choice.pickIndex === i && <span className="pick-tag">router pick</span>}
                      </button>
                    </th>
                    <td className="r num">{fmtInt(s.total_tokens)}<small>{fmtInt(s.tokens_range[0])}–{fmtInt(s.tokens_range[1])}</small></td>
                    <td className="r num">{fmtUsd(s.est_usd[0] * 100)}<small>{fmtUsd(s.est_usd[1] * 100)}–{fmtUsd(s.est_usd[2] * 100)}</small></td>
                    <td className="r num">{pct(s.chance_right[0])}<small>{pct(s.chance_right[1])}–{pct(s.chance_right[2])}</small></td>
                    <td>{v ? <span className={`vlabel tone-${v.color}`}>{v.label}</span> : <span className="vlabel tone-base">Baseline</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <VerdictTicket s={shown} v={verdicts[shownIdx]} isPick={choice.pickIndex === shownIdx} value={settings.value} />
      </div>
      <p className="footnote">Ranges: 10th–90th percentile of the prediction. Est. $ = predicted tokens x public paid
        price; no money was spent. Tap a setup to read its verdict.</p>
      <RouterPanel q={q} settings={settings} choice={choice} draftCost={draftCost} />
    </>
  );
}

function VerdictTicket({ s, v, isPick, value }: { s: QSetup; v: Verdict | null; isPick: boolean; value: number }) {
  return (
    <aside className="ticket ticket-side" aria-live="polite" aria-label="Verdict">
      <span className="label">{s.name}{isPick ? " · router pick" : ""}</span>
      {!v ? (
        <>
          <div className="ticket-head tone-base"><Mark color="base" /><span className="ticket-verdict">Baseline fare</span></div>
          <p>L0 without reasoning is the cheapest setup; every other setup is compared with it.</p>
        </>
      ) : (
        <>
          <div className={`ticket-head tone-${v.color}`}><Mark color={v.color} play={s.name} /><span className="ticket-verdict">{v.label}</span></div>
          <p>{v.sentence}</p>
          <div className="ticket-rows">
            <div><span>Value of a right answer</span><b>{fmtUsd(value)}</b></div>
            {v.tokens_per_extra_right != null && <div><span>Tokens per extra right answer</span><b>{fmtInt(v.tokens_per_extra_right)}</b></div>}
          </div>
        </>
      )}
    </aside>
  );
}

function RouterPanel({ q, settings, choice, draftCost }: { q: Question; settings: Settings; choice: ReturnType<typeof choose>; draftCost: number }) {
  const limit = limitBytes(settings);
  const pick = choice.pick as QSetup | null;
  const rc = pick ? runCheck(pick.run.scan_bytes, pick.run.unchecked, limit, settings.onUnchecked) : null;
  return (
    <div className="panel router-panel">
      <div className="router-step">
        <span className="label">1 · Router pick</span>
        <p>{choice.reason}</p>
        <p className="field-note">Pre-flight cost: 1 draft SQL call, about est. {fmtUsd(draftCost)} per question.</p>
      </div>
      <div className="router-step">
        <span className="label">2 · Scan check before running (draft SQL)</span>
        <p className={choice.scan.blocked ? "tone-red-h" : ""}>{choice.scan.reason}</p>
      </div>
      <div className="router-step">
        <span className="label">3 · Scan check at run time (the real SQL)</span>
        {rc ? <p className={rc.ran ? "" : "tone-red-h"}>{rc.reason}</p> : <p>Nothing runs: the question was blocked before running.</p>}
      </div>
      <div className="router-step">
        <span className="label">4 · Result (replayed from the logged run)</span>
        {pick && rc ? (
          rc.ran ? (
            <p>
              {pick.run.correct ? <b className="tone-green-h">Right.</b> : <b className="tone-red-h">Wrong.</b>}{" "}
              Answer {showAnswer(pick.run.answer)} · {fmtInt(pick.run.tokens)} tokens · est. {fmtUsd(pick.run.est_usd)}
              {pick.run.scan_bytes != null && <> · scan {fmtBytes(pick.run.scan_bytes)}</>}.{" "}
              <Link to={`/results?q=${q.id}&setup=${setupSlug(pick)}`} className="btn-link">See the SQL and actual vs predicted</Link>
            </p>
          ) : (
            <p>Not run, so graded wrong. In the log this setup {pick.run.correct ? "answered right" : "answered wrong"} when it ran without the check.{" "}
              <Link to={`/results?q=${q.id}&setup=${setupSlug(pick)}`} className="btn-link">See that logged run</Link></p>
          )
        ) : <p>No setup is run.</p>}
      </div>
    </div>
  );
}
