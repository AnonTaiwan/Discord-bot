import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./index.css";

// Blur native <select> after a pointer-driven selection so Chrome/macOS
// doesn't leave a stuck focus ring, while keeping keyboard navigation intact.
let lastInputWasPointer = false;
document.addEventListener(
  "pointerdown",
  () => {
    lastInputWasPointer = true;
  },
  true,
);
document.addEventListener(
  "keydown",
  () => {
    lastInputWasPointer = false;
  },
  true,
);
document.addEventListener(
  "change",
  (e) => {
    if (lastInputWasPointer && e.target instanceof HTMLSelectElement) {
      e.target.blur();
    }
  },
  true,
);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
