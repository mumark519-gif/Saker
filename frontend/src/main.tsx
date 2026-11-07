import React from "react";
import ReactDOM from "react-dom/client";
import App from "./app/App";
import "./styles.css";
import "katex/dist/katex.min.css";
import "./styles/falcon-ui.css";
import "./styles/complete-ui.css";
import "./styles/foundation.css";
import "./styles/auth-premium.css";
import "./styles/premium-shell.css";
import "./styles/surfaces-premium.css";
import "./styles/claude-product.css";
import "./styles/claude-layout.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
