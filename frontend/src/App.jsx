import { useEffect, useState } from "react";
import { api } from "./api";
import Dashboard from "./Dashboard";
import Logo from "./Logo";

function Login({ onLogin }) {
  const [signUp, setSignUp] = useState(false);
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function switchMode() {
    setSignUp(!signUp);
    setError("");
  }

  async function submit(e) {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(e.target));
    if (signUp && v.password !== v.confirm) return setError("The two passwords do not match.");
    setBusy(true);
    setError("");
    try {
      onLogin(await api(signUp ? "/auth/signup" : "/auth/login", "POST",
        signUp ? { email: v.email, password: v.password } : { username: v.email, password: v.password }));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <section className="brand">
        <Logo size={64} />
        <h1>TimeTableOptimizer</h1>
        <p>University timetables, from teacher allocation to a clash-free week.</p>
        <div className="week" aria-hidden="true">
          {Array.from({ length: 25 }, (_, i) => <span key={i} />)}
        </div>
      </section>
      <form key={signUp} onSubmit={submit}>
        <h2>{signUp ? "Create account" : "Sign in"}</h2>
        <label>{signUp ? "Email" : "Email or username"}
          <input name="email" type={signUp ? "email" : "text"} autoComplete={signUp ? "email" : "username"} required autoFocus />
        </label>
        <label>Password
          <input name="password" type={show ? "text" : "password"} minLength={signUp ? 8 : undefined}
            autoComplete={signUp ? "new-password" : "current-password"} required />
        </label>
        {signUp && (
          <label>Confirm password
            <input name="confirm" type={show ? "text" : "password"} autoComplete="new-password" required />
          </label>
        )}
        <label className="inline"><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show password</label>
        {signUp && <small>Use at least 8 characters.</small>}
        {error && <p className="error" role="alert">{error}</p>}
        <button disabled={busy}>{busy ? "Please wait…" : signUp ? "Create account" : "Sign in"}</button>
        <p className="switch">
          {signUp ? "Already have an account?" : "New here?"}{" "}
          <button type="button" className="link" onClick={switchMode}>{signUp ? "Sign in" : "Create account"}</button>
        </p>
      </form>
    </main>
  );
}

export default function App() {
  const [user, setUser] = useState(undefined);

  useEffect(() => {
    api("/auth/me").then(setUser).catch(() => setUser(null));
  }, []);

  if (user === undefined) return null;
  if (!user) return <Login onLogin={setUser} />;

  async function logout() {
    await api("/auth/logout", "POST");
    setUser(null);
  }

  return <Dashboard user={user} onLogout={logout} />;
}
