import "./lib/storeApp"; // notices the Android app (?app=android) before anything renders
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { AuthProvider } from "./lib/auth";
import { ThemeProvider } from "./lib/theme";
import { ToastProvider } from "./lib/toast";
import "@fontsource-variable/schibsted-grotesk";
import "@fontsource-variable/jetbrains-mono";
import "./styles.css";
import "./styles/marketing.css";
import "./styles/dialog.css";
import "./styles/conversation.css";
import "./styles/checkout.css";
import { applyReadingPrefs } from "./lib/readingPrefs";
import { loadGoogleAds } from "./lib/googleAds";

applyReadingPrefs();
loadGoogleAds(); // Google Ads measurement, on saker.llc only (not code.saker.llc); see lib/googleAds.ts

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ThemeProvider>
        <AuthProvider>
          <ToastProvider>
            <App />
          </ToastProvider>
        </AuthProvider>
      </ThemeProvider>
    </BrowserRouter>
  </React.StrictMode>
);
