import { describe, expect, it } from "vitest";
import { backgroundLabel, checkJobLabel, jobOf, previewOf, stopJobLabel } from "./jobSteps";

const serving = { ok: true, job: { job_id: "3f9a1c2b", status: "serving", running: true, port: 5173, url: "https://5173-sbx.e2b.app" } };

describe("background job steps", () => {
  it("says a started dev server is serving and offers its preview", () => {
    expect(backgroundLabel("npm run dev -- --host 0.0.0.0", serving, false)).toBe("Started npm run dev -- --host 0.0.0.0 · serving on port 5173");
    expect(previewOf("run_terminal", serving)).toEqual({ url: "https://5173-sbx.e2b.app", port: 5173, onComputer: false });
  });

  it("says plainly when the server stopped right after starting, with no preview", () => {
    const failed = { ok: false, job: { job_id: "3f9a1c2b", status: "failed", running: false, exit_code: 1 } };
    expect(backgroundLabel("npm run dev", failed, false)).toBe("npm run dev stopped right after starting (exit code 1)");
    expect(previewOf("run_terminal", failed)).toBeNull();
  });

  it("covers still starting, unreachable, finished and the live line", () => {
    expect(backgroundLabel("npm run dev", null, true)).toBe("Starting npm run dev in the background");
    expect(backgroundLabel("npm start", { job: { job_id: "a", status: "running", running: true } }, false)).toBe("Started npm start · still starting");
    expect(backgroundLabel("npm run dev", { job: { job_id: "a", status: "running", running: true, port: 5173 } }, false))
      .toBe("Started npm run dev · port 5173, not reachable yet");
    expect(backgroundLabel("make watch", { job: { job_id: "a", status: "finished", running: false, exit_code: 0 } }, false))
      .toBe("Ran make watch in the background · finished");
    expect(backgroundLabel("x".repeat(80), null, true)).toMatch(/^Starting x{47}… in the background$/);
  });

  it("describes checks and stops", () => {
    const checked = { ok: true, job_id: "3f9a1c2b", command: "npm run dev", status: "serving", running: true, port: 3000, url: "https://3000-sbx.e2b.app" };
    expect(checkJobLabel({ job_id: "3f9a1c2b" }, checked, false)).toBe("Checked on npm run dev · serving on port 3000");
    expect(previewOf("check_job", checked)?.url).toBe("https://3000-sbx.e2b.app");
    expect(checkJobLabel({ job_id: "3f9a1c2b" }, { ...checked, status: "failed", running: false, exit_code: 2 }, false))
      .toBe("Checked on npm run dev · it stopped (exit code 2)");
    expect(checkJobLabel({}, { ok: true, jobs: [{ running: true }, { running: false }] }, false)).toBe("Checked background jobs · 1 running");
    expect(checkJobLabel({ job_id: "a" }, null, true)).toBe("Checking on a background job");
    expect(stopJobLabel({ ok: true, stopped: true }, false)).toBe("Stopped a background job");
    expect(stopJobLabel({ ok: true, stopped: false }, false)).toBe("The background job had already ended");
  });

  it("never offers a link that isn't a public https preview of a running job", () => {
    expect(previewOf("run_terminal", { job: { job_id: "a", running: true, url: "javascript:alert(1)" } })).toBeNull();
    expect(previewOf("check_job", { job_id: "a", running: false, url: "https://3000-sbx.e2b.app" })).toBeNull();
    expect(previewOf("read_file", serving)).toBeNull();
    expect(jobOf("run_terminal", { ok: true })).toBeNull();
    // On the person's computer only a plain localhost link, never another address.
    expect(previewOf("run_terminal", { job: { job_id: "a", running: true, where: "computer", url: "http://evil.example:80" } })).toBeNull();
    expect(previewOf("run_terminal", { job: { job_id: "a", running: true, url: "http://localhost:5173" } })).toBeNull();
  });

  it("offers localhost for a server on the person's own computer", () => {
    const local = { ok: true, job: { job_id: "3f9a1c2b", status: "serving", running: true, port: 5173, url: "http://localhost:5173", where: "computer" } };
    expect(backgroundLabel("npm run dev", local, false)).toBe("Started npm run dev · serving on port 5173 on your computer");
    expect(previewOf("run_terminal", local)).toEqual({ url: "http://localhost:5173", port: 5173, onComputer: true });
    expect(previewOf("check_job", { ...local.job, running: false })).toBeNull();
  });
});
