import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { prewake } from "./lib/prewake";

prewake(); // start waking the speech GPU now: it is warm by the time the visitor logs in and calls

// The launcher opens the app as ".../?code=XYZ": keep the access code (lib/api.ts sends it), then hide it from the URL.
const code = new URLSearchParams(location.search).get("code");
if (code) {
  localStorage.setItem("token", code);
  history.replaceState(null, "", location.pathname + location.hash);
}
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
