import { useEffect, useState } from "react";
import { api } from "./api";
import { clock } from "./TimetableView";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const toSeconds = (t) => Number(t.slice(0, 2)) * 3600 + Number(t.slice(3, 5)) * 60;

export default function UniversitySettings() {
  const [form, setForm] = useState({ term: "", open: "08:00", close: "17:00", days: [0, 1, 2, 3, 4] });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api("/settings").then((r) => { if (r.settings) { setForm(r.settings); setMessage("Saved settings loaded."); } }).catch(() => {});
  }, []);

  const set = (patch) => { setForm({ ...form, ...patch }); setMessage(""); };
  const toggle = (d) => set({ days: form.days.includes(d) ? form.days.filter((x) => x !== d) : [...form.days, d].sort() });

  async function save(e) {
    e.preventDefault();
    setError("");
    try {
      const r = await api("/settings", "PUT", form);
      setForm(r.settings);
      setMessage(`Saved: ${r.settings.term}, ${clock(toSeconds(r.settings.open))} to ${clock(toSeconds(r.settings.close))}, ${r.settings.days.map((d) => DAYS[d].slice(0, 3)).join(", ")}. New timetables will use these.`);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section className="card">
      <h2>University settings</h2>
      <form className="record" onSubmit={save}>
        <label>Academic term
          <input value={form.term} onChange={(e) => set({ term: e.target.value })} placeholder="e.g. Fall 2026" required />
        </label>
        <label>University opens
          <input type="time" value={form.open} onChange={(e) => set({ open: e.target.value })} required />
        </label>
        <label>University closes
          <input type="time" value={form.close} onChange={(e) => set({ close: e.target.value })} required />
        </label>
        <fieldset className="days">
          <legend>Working days</legend>
          {DAYS.map((d, i) => (
            <label key={d} className="inline"><input type="checkbox" checked={form.days.includes(i)} onChange={() => toggle(i)} />{d}</label>
          ))}
        </fieldset>
        <button>Save Settings</button>
      </form>
      <p>Classes are only placed inside these timings and on these days. A timetable keeps the settings it was generated with.</p>
      {message && <p>{message}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
