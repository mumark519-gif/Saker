import React, { useEffect, useState } from "react";
import { Alert, Pressable, SafeAreaView, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import * as SecureStore from "expo-secure-store";

function apiOrigin(value: string): string {
  if (!value) return "";
  try {
    const url = new URL(value);
    if (!url.username && !url.password && url.pathname === "/" && !url.search && !url.hash &&
        (url.protocol === "https:" || (url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname)))) return url.origin;
  } catch { /* invalid URL */ }
  return "";
}
const API = apiOrigin(process.env.EXPO_PUBLIC_FALCON_API_URL || "");
const SESSION_KEY = "falcon.mobile.access_token.v1";
class ApiError extends Error { constructor(message: string, readonly status: number) { super(message); } }
type Hub = { id: string; name: string };
type Step = { id: string; title: string; status: string; capability?: string | null; input?: Record<string, unknown> };
type Approval = { id: string; step_id: string; scope_hash: string; risk_level: number; status: string };
type Run = { id: string; project_id: string; title: string; goal: string; status: string; error?: string | null;
  proof_available: boolean; updated_at?: string; steps?: Step[]; approvals?: Approval[] };
type Login = { access_token?: string; mfa_required?: boolean; mfa_challenge?: string; detail?: string };

async function api<T>(path: string, token: string | null, options: RequestInit = {}): Promise<T> {
  if (!API) throw new Error("Set EXPO_PUBLIC_FALCON_API_URL to your Falcon API origin");
  const response = await fetch(`${API}${path}`, { ...options, headers: {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers,
  } });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { const body = await response.json(); message = String(body.detail || message); } catch { /* keep status */ }
    throw new ApiError(message, response.status);
  }
  return response.json();
}

function Button({ title, onPress, disabled = false }: { title: string; onPress: () => void; disabled?: boolean }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress}
    style={[styles.button, disabled && styles.disabled]}><Text style={styles.buttonText}>{title}</Text></Pressable>;
}

export default function App() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [hubs, setHubs] = useState<Hub[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<Run | null>(null);
  const [proof, setProof] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [restoring, setRestoring] = useState(true);
  const [error, setError] = useState("");

  async function clearLocalSession(): Promise<boolean> {
    let cleared = true;
    try { await SecureStore.deleteItemAsync(SESSION_KEY); }
    catch { cleared = false; }
    setToken(null); setRuns([]); setSelected(null); setProof(null);
    return cleared;
  }

  async function handleError(cause: unknown) {
    if (cause instanceof ApiError && cause.status === 401) {
      const cleared = await clearLocalSession();
      setError(cleared ? "Falcon session expired or was revoked. Sign in again."
        : "Session expired, but protected device storage could not be cleared. Check device storage before sharing it.");
    } else setError(String(cause));
  }

  async function acceptToken(accessToken: string) {
    try { await SecureStore.setItemAsync(SESSION_KEY, accessToken); }
    catch { setError("Signed in for this app session, but secure device storage is unavailable; sign-in will be needed after restart."); }
    setToken(accessToken); setPassword("");
  }

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const saved = await SecureStore.getItemAsync(SESSION_KEY);
        if (!saved || !API) return;
        await api<{ message: string }>("/profile", saved);
        if (active) setToken(saved);
      } catch (cause) {
        if (cause instanceof ApiError && cause.status === 401) {
          try { await SecureStore.deleteItemAsync(SESSION_KEY); } catch { /* report at next sign-in */ }
          if (active) setError("Stored session expired or was revoked. Sign in again.");
        } else if (active) setError(`Could not restore the device session: ${String(cause)}`);
      } finally { if (active) setRestoring(false); }
    })();
    return () => { active = false; };
  }, []);

  async function refresh(accessToken = token, selectedId = selected?.id) {
    if (!accessToken) return;
    const [projects, jobs] = await Promise.all([
      api<Hub[]>("/projects", accessToken), api<{ jobs: Run[] }>("/work/jobs", accessToken),
    ]);
    setHubs(projects); setRuns(jobs.jobs);
    if (selectedId) setSelected(await api<Run>(`/work/jobs/${encodeURIComponent(selectedId)}`, accessToken));
  }

  useEffect(() => {
    if (!token) return;
    void refresh(token).catch(cause => void handleError(cause));
    const timer = setInterval(() => void refresh(token).catch(cause => void handleError(cause)), 12000);
    return () => clearInterval(timer);
  }, [token, selected?.id]);

  async function signIn() {
    if (!API || !username || !password) return;
    setBusy(true); setError("");
    try {
      const form = new URLSearchParams({ username, password });
      const response = await fetch(`${API}/login`, { method: "POST", body: form.toString(),
        headers: { "Content-Type": "application/x-www-form-urlencoded" } });
      const data: Login = await response.json();
      if (!response.ok) throw new Error(data.detail || `Sign-in failed (${response.status})`);
      if (data.mfa_required && data.mfa_challenge) { setChallenge(data.mfa_challenge); return; }
      if (!data.access_token) throw new Error("Sign-in returned no session token");
      await acceptToken(data.access_token);
    } catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  async function verifyMfa() {
    if (!challenge) return;
    setBusy(true); setError("");
    try {
      const data = await api<Login>("/account/mfa/login", null, { method: "POST",
        body: JSON.stringify({ challenge_token: challenge, code: mfaCode }) });
      if (!data.access_token) throw new Error("MFA verification returned no session token");
      await acceptToken(data.access_token); setChallenge(null); setMfaCode("");
    } catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  async function openRun(id: string) {
    if (!token) return;
    setBusy(true); setError(""); setProof(null);
    try { setSelected(await api<Run>(`/work/jobs/${encodeURIComponent(id)}`, token)); }
    catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  async function cancelRun() {
    if (!token || !selected) return;
    setBusy(true); setError("");
    try { await api(`/work/jobs/${encodeURIComponent(selected.id)}/cancel`, token, { method: "POST" }); await refresh(token); }
    catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  function confirmDecision(approval: Approval, decision: "approve" | "reject") {
    if (!selected) return;
    const step = selected.steps?.find(item => item.id === approval.step_id);
    if (!step?.input) { setError("Exact step input is unavailable; review this Decision in Falcon web."); return; }
    const inputText = JSON.stringify(step.input);
    if (inputText.length > 1000) { setError("Step input is too large for a safe mobile confirmation. Review this Decision in Falcon web."); return; }
    Alert.alert(`${decision === "approve" ? "Approve" : "Reject"} scoped step?`,
      `Run: ${selected.title}\nStep: ${step.title}\nCapability: ${step.capability || "unspecified"}\nRisk: ${approval.risk_level}\nInput: ${inputText}\nScope: ${approval.scope_hash}`,
      [{ text: "Keep pending", style: "cancel" }, { text: decision === "approve" ? "Approve" : "Reject",
        style: decision === "reject" ? "destructive" : "default", onPress: () => { void decide(approval, decision); } }]);
  }

  async function decide(approval: Approval, decision: "approve" | "reject") {
    if (!token || !selected) return;
    setBusy(true); setError("");
    try { await api(`/work/jobs/${encodeURIComponent(selected.id)}/steps/${encodeURIComponent(approval.step_id)}/${decision}`,
      token, { method: "POST", body: JSON.stringify({ scope_hash: approval.scope_hash }) }); await refresh(token); }
    catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  async function loadProof() {
    if (!token || !selected) return;
    setBusy(true); setError("");
    try { setProof(await api<Record<string, unknown>>(`/work/jobs/${encodeURIComponent(selected.id)}/proof`, token)); }
    catch (cause) { await handleError(cause); }
    finally { setBusy(false); }
  }

  async function signOut() {
    const accessToken = token;
    setBusy(true); setError("");
    let serverFailed = false;
    try { if (accessToken) await api<{ message: string }>("/account/logout", accessToken, { method: "POST" }); }
    catch { serverFailed = true; }
    const cleared = await clearLocalSession();
    if (!cleared) setError("Protected device storage could not be cleared. Check device storage before sharing it.");
    else if (serverFailed) setError("Device session cleared, but server revocation could not be confirmed. Revoke this session in Falcon Settings when connected.");
    setBusy(false);
  }

  return <SafeAreaView style={styles.safe}><ScrollView contentContainerStyle={styles.content}>
    <View style={styles.header}><View><Text style={styles.eyebrow}>FALCON MOBILE</Text><Text style={styles.title}>Work monitor</Text></View>
      {token && <Button title="Sign out" disabled={busy} onPress={() => void signOut()} />}</View>
    {!API && <Text style={styles.error}>Set EXPO_PUBLIC_FALCON_API_URL to a reachable HTTPS Falcon API origin (or localhost for development).</Text>}
    {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
    {restoring ? <View style={styles.card}><Text style={styles.muted}>Checking saved device session…</Text></View>
    : !token ? <View style={styles.card}><Text style={styles.heading}>Sign in</Text>
      {challenge ? <><TextInput style={styles.input} placeholder="MFA or recovery code" placeholderTextColor="#9fa69e"
        value={mfaCode} onChangeText={setMfaCode} autoComplete="one-time-code" />
        <Button title="Verify" disabled={busy || mfaCode.length < 6} onPress={() => void verifyMfa()} /></>
      : <><TextInput style={styles.input} placeholder="Username" placeholderTextColor="#9fa69e" value={username}
        onChangeText={setUsername} autoCapitalize="none" autoComplete="username" />
        <TextInput style={styles.input} placeholder="Password" placeholderTextColor="#9fa69e" value={password}
          onChangeText={setPassword} secureTextEntry autoComplete="current-password" />
        <Button title="Sign in" disabled={busy || !API || !username || !password} onPress={() => void signIn()} /></>}
      <Text style={styles.muted}>The revocable session is stored in protected device storage when available. Sign-out clears it.</Text></View>
    : <><View style={styles.card}><View style={styles.row}><Text style={styles.heading}>Your Runs</Text>
      <Button title="Refresh" disabled={busy} onPress={() => void refresh().catch(cause => void handleError(cause))} /></View>
      {!runs.length && <Text style={styles.muted}>No Runs yet. Create one in Falcon web or desktop.</Text>}
      {runs.map(run => <Pressable key={run.id} accessibilityRole="button" onPress={() => void openRun(run.id)} style={styles.run}>
        <Text style={styles.runTitle}>{run.title}</Text><Text style={styles.muted}>{run.status} · {hubs.find(hub => hub.id === run.project_id)?.name || "Hub"}</Text></Pressable>)}</View>
      {selected && <View style={styles.card}><Text style={styles.heading}>{selected.title}</Text>
        <Text style={styles.muted}>Status: {selected.status}</Text><Text style={styles.body}>{selected.goal}</Text>
        {!!selected.error && <Text style={styles.error}>{selected.error}</Text>}
        {!["completed", "cancelled"].includes(selected.status) && <Button title="Cancel Run" disabled={busy}
          onPress={() => Alert.alert("Cancel Run?", selected.title, [{ text: "Keep", style: "cancel" },
            { text: "Cancel Run", style: "destructive", onPress: () => { void cancelRun(); } }])} />}
        <Text style={styles.subheading}>Steps</Text>
        {selected.steps?.length ? selected.steps.map(step => <Text key={step.id} style={styles.body}>{step.title} · {step.status}</Text>)
          : <Text style={styles.muted}>No persisted steps yet.</Text>}
        <Text style={styles.subheading}>Decisions</Text>
        {selected.approvals?.filter(item => item.status === "pending").map(item => <View key={item.id} style={styles.decision}>
          <Text style={styles.body}>{selected.steps?.find(step => step.id === item.step_id)?.title || item.step_id}</Text>
          <Text style={styles.muted}>Risk {item.risk_level} · scope {item.scope_hash}</Text>
          <Text style={styles.muted}>Input: {JSON.stringify(selected.steps?.find(step => step.id === item.step_id)?.input || {})}</Text>
          <View style={styles.row}><Button title="Approve" disabled={busy} onPress={() => confirmDecision(item, "approve")} />
            <Button title="Reject" disabled={busy} onPress={() => confirmDecision(item, "reject")} /></View></View>)}
        <Text style={styles.subheading}>Proof</Text>
        {selected.proof_available ? <><Button title="Load Proof" disabled={busy} onPress={() => void loadProof()} />
          {proof && <Text style={styles.body}>{JSON.stringify(proof, null, 2)}</Text>}</>
          : <Text style={styles.muted}>No verified Proof available yet.</Text>}
      </View>}</>}
  </ScrollView></SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: "#151716" }, content: { padding: 18, paddingBottom: 50 },
  header: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 20 },
  eyebrow: { color: "#b9ae91", fontSize: 11, letterSpacing: 2, fontWeight: "700" },
  title: { color: "#efece5", fontSize: 28, fontWeight: "700" },
  heading: { color: "#efece5", fontSize: 20, fontWeight: "700", marginBottom: 10 },
  subheading: { color: "#efece5", fontSize: 16, fontWeight: "700", marginTop: 20 },
  body: { color: "#e2e4dc", marginBottom: 8 }, muted: { color: "#b9beb5", marginBottom: 8 },
  error: { color: "#ffb2a7", marginBottom: 12 },
  card: { backgroundColor: "#202320", borderColor: "#3a3e3b", borderWidth: 1, borderRadius: 14, padding: 16, marginBottom: 16 },
  input: { color: "#efece5", backgroundColor: "#2a2e2a", borderColor: "#4a504a", borderWidth: 1,
    borderRadius: 8, padding: 12, marginBottom: 12 },
  button: { backgroundColor: "#3d463b", borderColor: "#697862", borderWidth: 1, borderRadius: 8,
    paddingHorizontal: 12, paddingVertical: 9, alignSelf: "flex-start", marginRight: 8, marginBottom: 8 },
  buttonText: { color: "#efece5", fontWeight: "600" }, disabled: { opacity: 0.45 },
  row: { flexDirection: "row", alignItems: "center", flexWrap: "wrap", justifyContent: "space-between" },
  run: { borderTopWidth: 1, borderColor: "#3a3e3b", paddingVertical: 12 },
  runTitle: { color: "#efece5", fontWeight: "600" },
  decision: { borderColor: "#4a504a", borderWidth: 1, borderRadius: 8, padding: 12, marginTop: 8 },
});
