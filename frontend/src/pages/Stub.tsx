export type StubPage = { path: string; title: string; lede: string; phase: string; plans: string[] };

export const STUBS: StubPage[] = [
  { path: "/ask", title: "Ask", phase: "Phase 10",
    lede: "Type a data question and get a fare quote for every setup: predicted tokens, est. cost, chance right, and the worth-it verdict. Then run the one you choose.",
    plans: ["Question box with the four context levels and reasoning on/off", "Quote table with the verdict sentence per setup", "Run button that turns into its own progress bar"] },
  { path: "/results", title: "Results", phase: "Phase 10",
    lede: "The answer, the SQL the agent wrote, and the actual tokens and est. cost next to what was predicted.",
    plans: ["Answer and SQL", "Actual vs predicted tokens and est. cost", "Search across past runs"] },
  { path: "/analysis", title: "Analysis", phase: "Phase 5",
    lede: "Cost against accuracy for every context level and difficulty, and how well the pre-flight estimate predicted the real run.",
    plans: ["Cost vs accuracy per level and difficulty", "Predicted vs actual chart"] },
  { path: "/settings", title: "Settings", phase: "Phase 10",
    lede: "What a right answer is worth to you (default $1.00) and the most data one query may scan.",
    plans: ["Value of a right answer", "Max data scanned per query", "Clear the cache or the run log, with hold to confirm"] },
];

export function Stub({ page }: { page: StubPage }) {
  return (
    <section className="wrap stub">
      <h1>{page.title}</h1>
      <p className="stub-lede">{page.lede}</p>
      {page.plans.length > 0 && (
        <div className="stub-panel lift">
          <span className="label">Not built yet{page.phase ? ` · planned for ${page.phase}` : ""}</span>
          <ul>{page.plans.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
    </section>
  );
}
