import { useEffect, useState } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { Nav } from "./components/Nav";
import { Footer } from "./components/Footer";
import { initialTheme, type Theme } from "./effects/InkThemeToggle";
import { Home } from "./pages/Home";
import { Stub, STUBS } from "./pages/Stub";

export function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
      <Nav theme={theme} setTheme={setTheme} />
      <main id="main">
        <Routes>
          <Route path="/" element={<Home />} />
          {STUBS.map((s) => <Route key={s.path} path={s.path} element={<Stub page={s} />} />)}
          <Route path="*" element={<Stub page={{ path: "*", title: "Off the meter", lede: "This page doesn't exist. The routes are Ask, Results, Analysis and Settings.", phase: "", plans: [] }} />} />
        </Routes>
      </main>
      <Footer />
    </>
  );
}
