import { Link, NavLink } from "react-router-dom";
import { InkThemeToggle, type Theme } from "../effects/InkThemeToggle";
import { OriginMenu } from "../effects/OriginMenu";

export const LINKS = [
  { to: "/ask", label: "Ask" },
  { to: "/results", label: "Results" },
  { to: "/analysis", label: "Analysis" },
  { to: "/settings", label: "Settings" },
];

export function Nav({ theme, setTheme }: { theme: Theme; setTheme: (t: Theme) => void }) {
  return (
    <header className="wrap">
      <nav className="nav" aria-label="Main">
        <Link to="/" className="brand">Token <span>ROI</span> Tracker</Link>
        <div className="nav-links">
          {LINKS.map((l) => <NavLink key={l.to} to={l.to} className="nav-link">{l.label}</NavLink>)}
          <InkThemeToggle theme={theme} setTheme={setTheme} />
          <OriginMenu>
            {(close) => (
              <>
                <Link to="/" className="brand" onClick={close} style={{ fontSize: 22, border: 0, marginBottom: 24 }}>Token <span>ROI</span> Tracker</Link>
                {LINKS.map((l) => <NavLink key={l.to} to={l.to} onClick={close}>{l.label}</NavLink>)}
              </>
            )}
          </OriginMenu>
        </div>
      </nav>
    </header>
  );
}
