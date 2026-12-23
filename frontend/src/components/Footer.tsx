export function Footer() {
  return (
    <footer className="wrap">
      <div className="footer">
        <p>
          <span className="display" style={{ color: "var(--text)", fontSize: 18 }}>Token ROI Tracker</span><br />
          A pre-flight cost estimator for AI data-analysis questions. All member data is generated fake insurance data.
          Dollar figures are estimates (tokens x public paid price); the project runs on free tiers.
        </p>
        <p className="num" style={{ fontSize: 12 }}>
          <a href="https://github.com/yugarya-813/token-roi">Source on GitHub</a><br />
          <a href="https://github.com/yugarya-813/token-roi/blob/main/docs/writeup.md">One-page write-up</a><br />
          <a href="https://github.com/yugarya-813/token-roi/blob/main/docs/results.md">Full results</a>
        </p>
      </div>
    </footer>
  );
}
