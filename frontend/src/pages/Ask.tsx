import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Loading, Missing, PageHead, SettingsLine, usePageTitle } from "../components/Page";
import { QuoteTable, VerdictTicket } from "../components/Quote";
import { TypedQuote } from "../components/TypedQuote";
import { isTypedHash, TYPED_HASH } from "../data/estimator";
import { choose, fmtBytes, fmtUsd, quoteVerdicts, runCheck } from "../data/policy";
import { setupSlug, showAnswer, useQuestions, type QSetup, type Question } from "../data/questions";
import { limitBytes, useSettings, type Settings } from "../data/settings";
import { fmtInt } from "../data/summary";
import { SegmentedControl } from "../effects/SegmentedControl";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const SETS = [{ value: "all", label: "All" }, { value: "bank", label: "Bank" }, { value: "unseen", label: "New" }];
const DIFFS = ["all", "easy", "medium", "hard", "vague"];

const MODES = [{ value: "logged", label: "Logged questions" }, { value: "typed", label: "Type your own" }];

export function Ask() {
  const [settings] = useSettings();
  const [params] = useSearchParams();
  const { hash, search } = useLocation();
  const navigate = useNavigate();
  const typed = isTypedHash(hash);
  const qid = params.get("q") ?? "Q008";
  usePageTitle(typed ? "Price your question" : `Ask ${qid}`);
  return (
    <section className="wrap page">
      <PageHead title="Ask" lede={<>Read a question's fare before it runs: predicted tokens and est. cost for all 8 setups, and
        whether the extra tokens are worth it. Pick a logged question to also see what its run really did, or type your own
        to get the price only.</>} />
      <div className="ask-mode">
        <SegmentedControl label="Kind of question" options={MODES} value={typed ? "typed" : "logged"} variant="ground"
          onChange={(m) => navigate({ search, hash: m === "typed" ? TYPED_HASH : "" })} />
      </div>
      {typed ? <TypedQuote settings={settings} /> : <Logged qid={qid} settings={settings} />}
    </section>
  );
}

function Logged({ qid, settings }: { qid: string; settings: Settings }) {
  const load = useQuestions();
  const [, setParams] = useSearchParams();
  return (
    <>
      <p className="notice">
        <span className="label">Logged: price and real result</span>
        This site has no backend and no API key, so it can't run new questions. These 120 were run before; each quote and
        result is replayed from the logs. To run your own, use <code>python -m router.run "your question" --run</code> locally.
      </p>
      {load.state === "loading" ? <Loading what="the logged questions" /> : load.state === "missing" ? <Missing file="questions.json" /> : (
        <AskBody questions={load.data.questions} qid={qid} settings={settings} draftCost={load.data.draft_cost_usd}
          onPick={(id) => setParams({ q: id }, { replace: false })} />
      )}
    </>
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
        <Quote q={q} settings={settings} draftCost={draftCost} />
      </div>
    </div>
  );
}

function Picker({ questions, selected, onPick }: { questions: Question[]; selected: string; onPick: (id: string) => void }) {
  const [text, setText] = useState("");
  const [set, setSet] = useState<string>("all");
  const [diff, setDiff] = useState("all");
  const reduced = useReducedMotion();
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
        <SegmentedControl label="Question set" options={SETS} value={set} onChange={setSet} variant="ground" />
        <label className="select">
          <span className="sr-only">Difficulty</span>
          <select value={diff} onChange={(e) => setDiff(e.target.value)}>
            {DIFFS.map((d) => <option key={d} value={d}>{d === "all" ? "Any difficulty" : d}</option>)}
          </select>
        </label>
      </div>
      <p className="label picker-count" aria-live="polite">{shown.length} shown</p>
      <ul className="picker-list">
        <AnimatePresence initial={false} mode="popLayout">
        {shown.map((x) => (
          <motion.li key={x.id} layout={reduced ? false : "position"}
            initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} exit={reduced ? undefined : { opacity: 0 }}
            transition={tween(DUR.fast)}>
            <button type="button" className="picker-item" aria-current={x.id === selected || undefined} onClick={() => onPick(x.id)}>
              <span className="num picker-id">{x.id}</span>
              <span className="picker-q">{x.question}</span>
              <span className="picker-meta">{x.difficulty}{x.set === "unseen" ? " · new" : ""}</span>
            </button>
          </motion.li>
        ))}
        </AnimatePresence>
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
  // a new question: back to the router's pick, and replay the row stagger (the odometers roll on their own)
  const [round, setRound] = useState(0);
  useEffect(() => { setSel(null); setRound((r) => r + 1); }, [q.id]);
  const shownIdx = sel ?? choice.pickIndex ?? 0;
  const shown = q.setups[shownIdx];
  return (
    <>
      <div className="quote-wrap">
        <QuoteTable setups={q.setups} verdicts={verdicts} pick={choice.pickIndex} pickTag="router pick" selected={shownIdx}
          onSelect={setSel} watch={q.id} round={round % 2 ? "a" : "b"} accuracyHead="Chance right"
          caption={`Pre-flight quote for ${q.id}: every setup, predicted before running`} />
        <VerdictTicket key={`${q.id}-${shownIdx}`} s={shown} v={verdicts[shownIdx]} pickTag={choice.pickIndex === shownIdx ? "router pick" : null} value={settings.value} />
      </div>
      <p className="footnote">Ranges: 10th–90th percentile of the prediction. Est. $ = predicted tokens x public paid
        price; no money was spent. Tap a setup to read its verdict.</p>
      <RouterPanel key={`${q.id}-${choice.pickIndex}-${settings.value}-${settings.maxScanMb}-${settings.onUnchecked}`}
        q={q} settings={settings} choice={choice} draftCost={draftCost} />
    </>
  );
}

function RouterPanel({ q, settings, choice, draftCost }: { q: Question; settings: Settings; choice: ReturnType<typeof choose>; draftCost: number }) {
  const limit = limitBytes(settings);
  const pick = choice.pick as QSetup | null;
  const rc = pick ? runCheck(pick.run.scan_bytes, pick.run.unchecked, limit, settings.onUnchecked) : null;
  const reduced = useReducedMotion();
  // steps 1 to 4 tick in like a checklist, replayed whenever the pick or the settings change
  const stepIn = (i: number) => reduced ? {} : {
    initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, transition: tween(DUR.base, i * 0.09),
  };
  return (
    <div className="panel router-panel">
      <motion.div className="router-step" {...stepIn(0)}>
        <span className="label">1 · Router pick</span>
        <p>{choice.reason}</p>
        <p className="field-note">Pre-flight cost: 1 draft SQL call, about est. {fmtUsd(draftCost)} per question.</p>
      </motion.div>
      <motion.div className="router-step" {...stepIn(1)}>
        <span className="label">2 · Scan check before running (draft SQL)</span>
        <p className={choice.scan.blocked ? "tone-red-h" : ""}>{choice.scan.reason}</p>
      </motion.div>
      <motion.div className="router-step" {...stepIn(2)}>
        <span className="label">3 · Scan check at run time (the real SQL)</span>
        {rc ? <p className={rc.ran ? "" : "tone-red-h"}>{rc.reason}</p> : <p>Nothing runs: the question was blocked before running.</p>}
      </motion.div>
      <motion.div className="router-step" {...stepIn(3)}>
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
      </motion.div>
    </div>
  );
}
