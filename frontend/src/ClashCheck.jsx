import { useEffect, useState } from "react";
import { api } from "./api";
import { clock } from "./TimetableView";
import VersionPicker from "./VersionPicker";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function ClashTable({ clashes }) {
  return (
    <div className="table">
      <table className="tt">
        <thead><tr><th>Type</th><th>Day and time</th><th>Departments</th><th>Classes involved</th><th>Explanation</th></tr></thead>
        <tbody>
          {clashes.map((c, i) => (
            <tr key={i}>
              <td>{c.categories.join(" + ")}</td>
              <td>{c.day}, {clock(c.start)} to {clock(c.end)}</td>
              <td>{c.departments.join(" and ")}</td>
              <td>{c.classes.map((k, j) => <div key={j}>{k.subject}, {k.department} {k.semester}, {k.teacher}{k.room && `, ${k.room}`}</div>)}</td>
              <td>{c.explanation}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Moves({ moves }) {
  return (
    <div className="table"><table>
      <thead><tr><th>Subject</th><th>Teacher</th><th>Was</th><th>Now</th></tr></thead>
      <tbody>{moves.map((m, i) => (
        <tr key={i}><td>{m.subject}</td><td>{m.teacher}</td>
          <td>{DAYS[m.from_day]} {clock(m.from_start)}{m.from_room && `, ${m.from_room}`}</td>
          <td>{DAYS[m.to_day]} {clock(m.to_start)}{m.to_room && `, ${m.to_room}`}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

export default function ClashCheck({ selectedId }) {
  const [id, setId] = useState(selectedId ?? null);
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { setId(selectedId ?? null); setFound(null); }, [selectedId]);

  async function check(target = id) {
    setBusy(true);
    setError("");
    try {
      const report = await api("/clash/check", "POST", { timetable_ids: [target] });
      setFound({ id: target, report });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <VersionPicker value={id} onChange={(v) => { setId(v); setFound(null); }} />
      <p>
        <button onClick={() => check()} disabled={busy || !id}>{busy ? "Working…" : "Check Clashes"}</button>{" "}
        <button className="ghost" onClick={() => { setId(null); setFound(null); setError(""); }}>Clear</button>{" "}
        Looks only at the chosen timetable for teacher, room and time clashes. Nothing is changed.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      {found && (
        <>
          <h3>Timetable #{found.id}</h3>
          <p>
            {found.report.clashes.length === 0 ? "No teacher, room or time clashes found." : `${found.report.clashes.length} problem(s). ` +
              Object.entries(found.report.counts).map(([k, n]) => `${k}: ${n}`).join(", ") + "."}
          </p>
          {found.report.clashes.length > 0 && <ClashTable clashes={found.report.clashes} />}
        </>
      )}
    </>
  );
}
