import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../lib/api";

// Paddle's "default payment link" points here. Paddle adds ?_ptxn=<transaction> and Paddle.js
// opens the checkout for it. The plan changes only when Paddle's webhook reaches the API.
type PaddleJs = {
  Environment: { set: (env: string) => void };
  Initialize: (opts: { token: string; eventCallback?: (e: { name?: string }) => void }) => void;
};

function loadPaddle(): Promise<PaddleJs> {
  const w = window as unknown as { Paddle?: PaddleJs };
  if (w.Paddle) return Promise.resolve(w.Paddle);
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://cdn.paddle.com/paddle/v2/paddle.js";
    s.async = true;
    s.onload = () => (w.Paddle ? resolve(w.Paddle) : reject(new Error("Paddle didn't load")));
    s.onerror = () => reject(new Error("Paddle didn't load"));
    document.head.appendChild(s);
  });
}

export default function CheckoutPage() {
  const navigate = useNavigate();
  const [state, setState] = useState<"loading" | "open" | "done" | "error">("loading");

  useEffect(() => {
    const hasTransaction = new URLSearchParams(window.location.search).has("_ptxn");
    if (!hasTransaction) { setState("error"); return; }
    let cancelled = false;
    void Promise.all([api.paddleConfig(), loadPaddle()])
      .then(([cfg, Paddle]) => {
        if (cancelled) return;
        if (!cfg.client_token) throw new Error("not configured");
        if (cfg.environment === "sandbox") Paddle.Environment.set("sandbox");
        Paddle.Initialize({
          token: cfg.client_token,
          eventCallback: (e) => {
            if (e.name === "checkout.completed") {
              setState("done");
              setTimeout(() => navigate("/app/settings/plans?checkout=success", { replace: true }), 1500);
            }
            if (e.name === "checkout.closed") navigate("/pricing", { replace: true });
          },
        });
        setState("open");
      })
      .catch(() => !cancelled && setState("error"));
    return () => { cancelled = true; };
  }, [navigate]);

  return (
    <div className="mk-page mk-section mk-section-narrow" style={{ textAlign: "center", padding: "120px 24px" }}>
      {state === "loading" && <p>Opening secure checkout…</p>}
      {state === "open" && <p>Complete your payment in the checkout window.</p>}
      {state === "done" && <p>Payment received. Your plan updates in a few seconds.</p>}
      {state === "error" && (
        <p>Checkout couldn't open. <Link to="/pricing">Go back to pricing</Link> and try again.</p>
      )}
    </div>
  );
}
