import { render, screen } from "@testing-library/react";
import { afterEach } from "vitest";
import { Odometer } from "../src/effects/Odometer";
import { DecodeText } from "../src/effects/DecodeText";
import { setReducedMotion } from "./setup";

afterEach(() => setReducedMotion(false));

test("odometer exposes the real value and one rolling column per digit", () => {
  render(<Odometer value="$0.0014" />);
  const el = screen.getByLabelText("$0.0014");
  expect(el.querySelectorAll(".odo-col")).toHaveLength(5);
  expect(el.querySelectorAll(".odo-sym")).toHaveLength(2);
});

test("reduced motion: headline shows its final text at once", () => {
  setReducedMotion(true);
  const { container } = render(<DecodeText text="Read the fare" />);
  const visible = [...container.querySelectorAll("span[data-accent], span[style*='inline-block'] > span")]
    .filter((s) => s.children.length === 0 && (s as HTMLElement).style.visibility !== "hidden")
    .map((s) => s.textContent).join("");
  expect(visible.replace(/\s/g, "")).toBe("Readthefare");
  expect(container.querySelectorAll("span[style*='absolute']")).toHaveLength(0); // no scrambled overlays
});
