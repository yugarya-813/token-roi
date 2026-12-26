import { usePageTitle } from "../components/Page";

export type StubPage = { path: string; title: string; lede: string; phase: string; plans: string[] };

export function Stub({ page }: { page: StubPage }) {
  usePageTitle(page.title);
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
