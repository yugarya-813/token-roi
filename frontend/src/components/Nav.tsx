import { motion } from "motion/react";
import { Link, NavLink } from "react-router-dom";
import { SPRING } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";
import { InkThemeToggle, type Theme } from "../effects/InkThemeToggle";
import { OriginMenu } from "../effects/OriginMenu";

export const LINKS = [
  { to: "/ask", label: "Ask" },
  { to: "/results", label: "Results" },
  { to: "/analysis", label: "Analysis" },
  { to: "/budget", label: "Budget" },
  { to: "/settings", label: "Settings" },
];

export function Nav({ theme, setTheme }: { theme: Theme; setTheme: (t: Theme) => void }) {
  const reduced = useReducedMotion();
  return (
    <header className="wrap">
      <nav className="nav" aria-label="Main">
        <Link to="/" className="brand">Token <span>ROI</span> Tracker</Link>
        <div className="nav-links">
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} className="nav-link">
              {({ isActive }) => (
                <>
                  {l.label}
                  {/* one underline that slides to the active tab */}
                  {isActive && <motion.span layoutId="nav-underline" className="nav-underline" aria-hidden="true"
                    transition={reduced ? { duration: 0 } : SPRING} />}
                </>
              )}
            </NavLink>
          ))}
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
