import { useEffect, useState } from "react";
import { api } from "./api";
import { ClashTable, Moves } from "./ClashCheck";
import TimetableView from "./TimetableView";

export default function CrossCheck() {
  const [versions, setVersions] = useState([]);
  const [picked, setPicked] = useState([]);
  const [externalSchedules, setExternalSchedules] = useState([]);
  const [externalPicked, setExternalPicked] = useState([]);
  const [report, setReport] = useState(null);
  const [mover, setMover] = useState("");
  const [fixed, setFixed] = useState(null);
  const [corrected, setCorrected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = () => api("/timetable/list").then((r) => setVersions(r.versions)).catch(() => {});
  useEffect(() => {
    load();
    api("/external-schedules").then((items) => {
      setExternalSchedules(items);
      setExternalPicked(items.map((item) => item.id));
    }).catch((e) => setError(e.message));
  }, []);

  const clearResults = () => { setReport(null); setFixed(null); setCorrected(null); };
  const toggle = (id) => { setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]); clearResults(); };
  const toggleExternal = (id) => {
    setExternalPicked(externalPicked.includes(id) ? externalPicked.filter((x) => x !== id) : [...externalPicked, id]);
    clearResults();
  };

  async function run(work) {
    setBusy(true);
    setError("");
    try { await work(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const uploadExternal = (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    return run(async () => {
      const item = await api("/external-schedules", "POST", form);
      setExternalSchedules((items) => [item, ...items]);
      setExternalPicked((ids) => [...new Set([...ids, item.id])]);
      e.target.reset();
      clearResults();
    });
  };
  const removeExternal = (id) => run(async () => {
    await api(`/external-schedules/${id}`, "DELETE");
    setExternalSchedules((items) => items.filter((item) => item.id !== id));
    setExternalPicked((ids) => ids.filter((selected) => selected !== id));
    clearResults();
  });
  const check = () => run(async () => {
    setFixed(null);
    setMover(String(picked[0]));
    setReport(await api("/clash/cross", "POST", { timetable_ids: picked, external_schedule_ids: externalPicked }));
  });
  const fix = () => run(async () => {
    const changedId = Number(mover);
    const others = picked.filter((x) => x !== changedId);
    const result = await api("/resolution/fix_all", "POST", {
      timetable_id: changedId, with_ids: others, external_schedule_ids: externalPicked,
    });
    setFixed(result);
    await load();
    if (result.id) {
      const [updatedReport, timetable] = await Promise.all([
        api("/clash/cross", "POST", { timetable_ids: [...others, result.id], external_schedule_ids: externalPicked }),
        api(`/timetable/${result.id}`),
      ]);
      setReport(updatedReport);
      setCorrected(timetable);
      setPicked([...others, result.id]);
      setMover(String(result.id));
    }
  });

  return (
    <>
      <fieldset>
        <legend>Department timetables</legend>
        {versions.map((v) => (
          <label key={v.id} className="inline">
            <input type="checkbox" checked={picked.includes(v.id)} onChange={() => toggle(v.id)} />
            #{v.id} {v.origin}, {v.departments.join(", ")}
          </label>
        ))}
      </fieldset>
      <section>
        <h3>External teacher timetables</h3>
        <p>Upload an Excel or CSV file with one class per row and Teacher, Day, Start, End and Subject columns. All uploaded schedules constrain new generation until removed; choose which ones to include in this cross-department check.</p>
        <form className="record" onSubmit={uploadExternal}>
          <label>External timetable file
            <input name="file" type="file" accept=".xlsx,.xls,.csv" required />
          </label>
          <button disabled={busy}>{busy ? "Uploading…" : "Upload timetable"}</button>
        </form>
        {externalSchedules.length > 0 && (
          <fieldset>
            <legend>Schedules to check against</legend>
            {externalSchedules.map((schedule) => (
              <div key={schedule.id}>
                <label className="inline">
                  <input type="checkbox" checked={externalPicked.includes(schedule.id)} onChange={() => toggleExternal(schedule.id)} />
                  {schedule.filename} ({schedule.rows} classes)
                </label>{" "}
                <button type="button" className="ghost" onClick={() => removeExternal(schedule.id)}>Remove</button>
              </div>
            ))}
          </fieldset>
        )}
      </section>
      <p><button onClick={check} disabled={busy || !picked.length || picked.length + externalPicked.length < 2}>Check Cross-Department Clashes</button>{" "}
        <button className="ghost" onClick={() => { setPicked([]); clearResults(); setError(""); }}>Clear</button> Choose at least one department timetable and either another timetable or an uploaded external schedule.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {report && (
        <>
          {report.notes.map((n) => <p key={n}>{n}</p>)}
          {report.external_schedules?.length > 0 && <p>Compared with uploaded schedules: {report.external_schedules.join(", ")}.</p>}
          <p>{report.clashes.length === 0 ? "No clashes between these timetables." : `${report.clashes.length} clash(es) between departments, reported for both. ` +
            Object.entries(report.by_department).map(([d, n]) => `${d}: ${n}`).join(", ") + "."}</p>
          {report.shared_teachers.length > 0 && <p>Teachers working in more than one department: {report.shared_teachers.map((t) => `${t.teacher} (${t.departments.join(", ")})`).join("; ")}.</p>}
          {report.clashes.length > 0 && (
            <>
              <ClashTable clashes={report.clashes} />
              <p>
                <label className="inline">Fix by changing the classes of{" "}
                  <select value={mover} onChange={(e) => setMover(e.target.value)}>
                    {picked.map((id) => <option key={id} value={id}>#{id} {versions.find((v) => v.id === id)?.departments.join(", ")}</option>)}
                  </select>
                </label>{" "}
                <button onClick={fix} disabled={busy}>Apply fixes and generate corrected timetable</button>
              </p>
            </>
          )}
        </>
      )}
      {fixed && (
        <>
          {fixed.id ? <p><strong>Corrected timetable #{fixed.id} was created. The other timetables were not changed. The result above is checked again with it.</strong></p> : <p><strong>No clash could be fixed automatically.</strong></p>}
          {fixed.moves.length > 0 && <Moves moves={fixed.moves} />}
        </>
      )}
      {corrected && (
        <>
          <h3>Corrected timetable #{corrected.id}</h3>
          <p><strong>{report?.clashes.length === 0 ? "Verified: no clashes remain between the selected timetables." : `${report?.clashes.length} clash(es) remain between the selected timetables.`}</strong></p>
          <TimetableView timetable={corrected} />
        </>
      )}
    </>
  );
}
