import "./lib/storeApp"; // notices the Android app (?app=android) before anything renders
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./app/App";
import { captureArrival } from "./lib/arrival";
import "./styles/auth-premium.css";
import "./work/work.css";
import "./work/shell.css";
import "./work/conversation.css";
import { applyReadingPrefs } from "./work/readingPrefs";

captureArrival();
applyReadingPrefs();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
