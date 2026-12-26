import { useState } from "react";
import { api } from "./api";
import { clock } from "./TimetableView";

export default function OffDays({ timetable, onShow }) {
  const [counts, setCounts] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const keyOf = (g) => `${g.department}|${g.semester}`;

  async function adjust() {
    setBusy(true);
    setError("");
    try {
      const off_days = timetable.groups.map((g) => ({ department: g.department, semester: g.semester, days: Number(counts[keyOf(g)] || 0) }));
      onShow(await api("/timetable/adjust", "POST", { timetable_id: timetable.id, off_days }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (!timetable.groups) return <p>Generate the timetable again once to enable off-days.</p>;
  return (
    <>
      <p>Off-days for each semester (0 means no off-day). The adjusted timetable is saved as a new version, so the one you chose stays available.</p>
      <div className="counts">
        {timetable.groups.map((g) => (
          <label key={keyOf(g)}>{g.department}, semester {g.semester}
            <input type="number" min="0" max={(timetable.working_days?.length ?? 5) - 1} value={counts[keyOf(g)] ?? 0}
              onChange={(e) => setCounts({ ...counts, [keyOf(g)]: e.target.value })} />
          </label>
        ))}
      </div>
      <p><button onClick={adjust} disabled={busy}>{busy ? "Adjusting, please wait…" : "Adjust Timetable"}</button></p>
      {error && <p className="error" role="alert">{error}</p>}
      {timetable.off_summary && (
        <>
          <h3>Result for timetable #{timetable.id}</h3>
          <div className="table"><table>
            <thead><tr><th>Semester</th><th>Requested off-days</th><th>Days with no classes</th></tr></thead>
            <tbody>{timetable.off_summary.map((o) => (
              <tr key={o.department + o.semester}><td>{o.department}, semester {o.semester}</td><td>{o.requested}</td><td>{o.off_days.join(", ")}</td></tr>
            ))}</tbody>
          </table></div>
          <h3>{timetable.changes.length} class(es) moved from timetable #{timetable.parent_id}</h3>
          {timetable.changes.length > 0 && (
            <div className="table"><table>
              <thead><tr><th>Subject</th><th>Semester</th><th>Teacher</th><th>Was</th><th>Now</th></tr></thead>
              <tbody>{timetable.changes.map((c, i) => (
                <tr key={i}><td>{c.subject}</td><td>{c.semester}</td><td>{c.teacher}</td>
                  <td>{timetable.days[c.from_day]} {clock(c.from_start)}</td><td>{timetable.days[c.to_day]} {clock(c.to_start)}</td></tr>
              ))}</tbody>
            </table></div>
          )}
        </>
      )}
    </>
  );
}
