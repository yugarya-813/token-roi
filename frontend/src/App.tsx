import { useEffect, useState } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { Nav } from "./components/Nav";
import { Footer } from "./components/Footer";
import { initialTheme, type Theme } from "./effects/InkThemeToggle";
import { Home } from "./pages/Home";
import { Stub } from "./pages/Stub";
import { Ask } from "./pages/Ask";
import { Results } from "./pages/Results";
import { Analysis } from "./pages/Analysis";
import { Budget } from "./pages/Budget";
import { Settings } from "./pages/Settings";
import { PageTransition } from "./effects/PageTransition";

export function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
      <Nav theme={theme} setTheme={setTheme} />
      <main id="main">
        <PageTransition key={pathname}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/results" element={<Results />} />
          <Route path="/analysis" element={<Analysis />} />
          <Route path="/budget" element={<Budget />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Stub page={{ path: "*", title: "Off the meter", lede: "This page doesn't exist. The routes are Ask, Results, Analysis, Budget and Settings.", phase: "", plans: [] }} />} />
        </Routes>
        </PageTransition>
      </main>
      <Footer />
    </>
  );
}
