import { useEffect, useState } from "react";
import { api } from "./api";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export default function Timetable() {
  const [versions, setVersions] = useState([]);
  const [open, setOpen] = useState(null);
  const [section, setSection] = useState("");
  const [busy, setBusy] = useState(false);
  const [moving, setMoving] = useState(null);
  const [choices, setChoices] = useState([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const run = async (work) => {
    setError("");
    try { await work(); } catch (e) { setError(e.message); }
  };
  const refresh = async () => setVersions(await api("/timetable/versions"));
  useEffect(() => { run(refresh); }, []);

  const view = (id) => run(async () => {
    const data = await api(`/timetable/versions/${id}`);
    setOpen(data);
    setSection([...new Set(data.entries.map((e) => e.section))].sort()[0] || "");
  });

  const startMove = (e) => run(async () => {
    setMessage("");
    setChoices(await api(`/timetable/versions/${open.id}/entries/${e.id}/options`));
    setMoving(e);
  });
  const applyMove = (ev) => {
    ev.preventDefault();
    const o = choices[ev.target.choice.value];
    run(async () => {
      const made = await api(`/timetable/versions/${open.id}/move`, "POST", { entry_id: moving.id, day: o.day, start: o.start, end: o.end, room_id: o.room_id });
      setMoving(null);
      await refresh();
      await view(made.id);
      setMessage(`Saved as new version #${made.id}. The earlier version is unchanged.`);
    });
  };

  const entries = (open?.entries || []).filter((e) => e.section === section);
  const cols = [...new Set((open?.entries || []).map((e) => e.day))].sort();
  const times = [...new Set(entries.map((e) => e.start))].sort();

  return (
    <>
      <h1>Timetables</h1>
      <p>
        <button disabled={busy} onClick={() => run(async () => {
          setBusy(true);
          try { await api("/timetable/generate", "POST", { term: "Fall 2026" }); await refresh(); } finally { setBusy(false); }
        })}>{busy ? "Generating, about 30 seconds…" : "Generate 3 alternatives"}</button>
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="table">
        <table>
          <thead><tr><th>Version</th><th>Type</th><th>Score</th><th>Gaps</th><th>Late classes</th><th>Uneven days</th><th>Shortened classes</th><th>Actions</th></tr></thead>
          <tbody>
            {versions.map((v) => (
              <tr key={v.id}>
                <td>#{v.id}{v.parent_id && ` (from #${v.parent_id})`}</td>
                <td>{v.origin}{v.saved && " (saved)"}</td>
                <td>{v.score}</td>
                <td>{v.score_details?.gaps}</td><td>{v.score_details?.late_classes}</td>
                <td>{v.score_details?.uneven_days}</td><td>{v.score_details?.shortened_classes}</td>
                <td>
                  <button onClick={() => view(v.id)}>View</button>{" "}
                  {v.origin === "generated" && <button onClick={() => run(async () => { await api(`/timetable/versions/${v.id}/select`, "POST"); await refresh(); })}>Select this one</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!versions.length && <p>No timetables yet. Confirm an allocation, then generate.</p>}
      {open && (
        <>
          <h2>Version #{open.id}</h2>
          <label className="inline">Section{" "}
            <select value={section} onChange={(e) => setSection(e.target.value)}>
              {[...new Set(open.entries.map((e) => e.section))].sort().map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          {message && <p>{message}</p>}
          {moving && (
            <form className="record" onSubmit={applyMove}>
              <label>Move {moving.course} ({moving.section}) to
                <select name="choice" required>
                  {choices.map((o, i) => <option key={i} value={i}>{DAYS[o.day]} {o.start}-{o.end}, {o.room}</option>)}
                </select>
              </label>
              {!choices.length && <p>No clash-free time or room is available for this class.</p>}
              <button disabled={!choices.length}>Move and save as new version</button>
              <button type="button" onClick={() => setMoving(null)}>Cancel</button>
            </form>
          )}
          <div className="table">
            <table>
              <thead><tr><th>Time</th>{cols.map((d) => <th key={d}>{DAYS[d]}</th>)}</tr></thead>
              <tbody>
                {times.map((t) => (
                  <tr key={t}>
                    <td>{t}</td>
                    {cols.map((d) => (
                      <td key={d}>{entries.filter((e) => e.day === d && e.start === t).map((e) => (
                        <div key={e.course}><strong>{e.course}</strong><br />{e.teacher}, {e.room}<br />{e.start}-{e.end}{e.fixed ? " (fixed)" : <> <button onClick={() => startMove(e)}>Move</button></>}</div>
                      ))}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
