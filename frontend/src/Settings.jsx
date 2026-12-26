import { useEffect, useState } from "react";
import { api } from "./api";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export default function Settings() {
  const [cfg, setCfg] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api("/settings").then(setCfg).catch((e) => setError(e.message)); }, []);
  if (!cfg) return error ? <p className="error">{error}</p> : null;
  const set = (key, value) => { setCfg({ ...cfg, [key]: value }); setMessage(""); };
  const save = async () => {
    setError("");
    try { await api("/settings", "PUT", cfg); setMessage("Settings saved. The next generation will use them."); }
    catch (e) { setError(e.message); }
  };
  return (
    <details open>
      <summary><strong>Timetable settings</strong></summary>
      <div className="settings">
        <fieldset><legend>Working days</legend>
          {DAYS.map((d, i) => (
            <label key={d} className="inline"><input type="checkbox" checked={cfg.working_days.includes(i)}
              onChange={(e) => set("working_days", e.target.checked ? [...cfg.working_days, i].sort() : cfg.working_days.filter((x) => x !== i))} /> {d}</label>
          ))}
        </fieldset>
        <label>Class periods, one per line (start-end)
          <textarea rows="6" value={cfg.periods} onChange={(e) => set("periods", e.target.value)} /></label>
        <label>Friday periods (leave empty to use the same)
          <textarea rows="6" value={cfg.friday_periods} onChange={(e) => set("friday_periods", e.target.value)} /></label>
        <fieldset><legend>Meetings per week by theory credit hours</legend>
          {["1", "2", "3", "4"].map((c) => (
            <label key={c} className="inline">{c}{c === "4" ? "+" : ""} credit: <input type="number" min="0" max="6" style={{ width: "4rem" }}
              value={cfg.theory_meetings[c]} onChange={(e) => set("theory_meetings", { ...cfg.theory_meetings, [c]: Number(e.target.value) })} /></label>
          ))}
          <label className="inline">Periods in one lab block: <input type="number" min="1" max="4" style={{ width: "4rem" }}
            value={cfg.lab_periods} onChange={(e) => set("lab_periods", Number(e.target.value))} /></label>
        </fieldset>
        <label>Rooms, one per line (name, classroom or lab, capacity)
          <textarea rows="6" value={cfg.rooms} onChange={(e) => set("rooms", e.target.value)} /></label>
        <p><button type="button" onClick={save}>Save settings</button></p>
        {message && <p>{message}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </div>
    </details>
  );
}
