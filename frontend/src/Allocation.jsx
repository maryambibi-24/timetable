import { useEffect, useState } from "react";
import { api } from "./api";
import Settings from "./Settings";

const FIELDS = ["program", "semester", "shift", "code", "title", "credit", "teacher", "room", "fixed_times"];

export default function Allocation() {
  const [uploads, setUploads] = useState([]);
  const [current, setCurrent] = useState(null);
  const [draft, setDraft] = useState(null);
  const [sheet, setSheet] = useState("");
  const [onlyErrors, setOnlyErrors] = useState(false);
  const [error, setError] = useState("");
  const [names, setNames] = useState([]);
  const [fill, setFill] = useState("");

  const run = async (work) => {
    setError("");
    try { await work(); } catch (e) { setError(e.message); }
  };
  const open = async (id) => {
    setCurrent(await api(`/allocation/${id}`));
    setDraft(null);
    setSheet("");
  };
  const reload = async () => {
    const data = await api(`/allocation/${current.id}`);
    setCurrent({ ...data, notes: current.notes });
    setDraft(null);
  };
  useEffect(() => {
    run(async () => {
      setUploads(await api("/allocation"));
      setNames((await api("/teachers")).map((t) => t.name));
    });
  }, []);

  const upload = (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    run(async () => {
      setCurrent(await api("/allocation", "POST", form));
      setUploads(await api("/allocation"));
      setSheet("");
    });
  };

  const rows = current?.rows || [];
  const shown = rows.filter((r) => (!sheet || r.sheet === sheet) && (!onlyErrors || r.errors.length));
  const bad = rows.filter((r) => r.errors.length).length;
  const locked = current?.status === "confirmed";
  const teachers = [...new Set([...names, ...rows.map((r) => r.teacher).filter(Boolean)])].sort();
  const missing = shown.filter((r) => !r.teacher).map((r) => r.id);
  const remove = (ids) => window.confirm(`Delete ${ids.length} row(s)?`) &&
    run(async () => { await api(`/allocation/${current.id}/delete`, "POST", ids); await reload(); });

  return (
    <>
      <h1>Allocation</h1>
      <Settings />
      <form className="record" onSubmit={upload}>
        <label>Term<input name="term" defaultValue="Fall 2026" required /></label>
        <label>Department and hall files<input name="files" type="file" multiple required accept=".xls,.xlsx,.csv" /></label>
        <button>Upload and combine</button>
        <label>Earlier uploads
          <select value={current?.id || ""} onChange={(e) => e.target.value && run(() => open(e.target.value))}>
            <option value="">Select…</option>
            {uploads.map((u) => <option key={u.id} value={u.id}>#{u.id} {u.filename}</option>)}
          </select>
        </label>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {current && (
        <>
          {current.notes.map((n) => <p key={n}>{n}</p>)}
          <p>{rows.length} rows, {bad} with errors. {locked && "Confirmed and locked."}</p>
          <p>
            <select value={sheet} onChange={(e) => setSheet(e.target.value)}>
              <option value="">All sheets</option>
              {[...new Set(rows.map((r) => r.sheet))].map((s) => <option key={s}>{s}</option>)}
            </select>{" "}
            <label className="inline"><input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} /> Errors only</label>{" "}
            {!locked && <>
              <button onClick={() => run(async () => {
                await api(`/allocation/${current.id}/rows`, "POST");
                const data = await api(`/allocation/${current.id}`);
                setCurrent({ ...data, notes: current.notes });
                setSheet("Added by you");
                setDraft(data.rows[data.rows.length - 1]);
              })}>Add course row</button>{" "}
              <button onClick={() => remove(shown.map((r) => r.id))} disabled={!shown.length}>Delete shown rows</button>{" "}
              <button disabled={bad > 0 || !rows.length} onClick={() => run(async () => { await api(`/allocation/${current.id}/confirm`, "POST"); await reload(); })}>Confirm allocation</button>
            </>}
          </p>
          {!locked && (
            <p>
              <input list="teachers" value={fill} placeholder="Teacher name" aria-label="Teacher name" onChange={(e) => setFill(e.target.value)} />{" "}
              <button disabled={!fill.trim() || !missing.length} onClick={() => run(async () => {
                await api(`/allocation/${current.id}/bulk?field=teacher&value=${encodeURIComponent(fill)}`, "POST", missing);
                setFill("");
                await reload();
              })}>Assign to the {missing.length} shown rows without a teacher</button>
            </p>
          )}
          <datalist id="teachers">{teachers.map((t) => <option key={t} value={t} />)}</datalist>
          <div className="table">
            <table>
              <thead><tr>{FIELDS.map((f) => <th key={f}>{f.replace("_", " ")}</th>)}<th>source</th><th>file row</th><th>errors</th><th>actions</th></tr></thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.id} className={r.errors.length ? "bad" : ""}>
                    {FIELDS.map((f) => (
                      <td key={f}>{draft?.id === r.id
                        ? <input aria-label={f} list={f === "teacher" ? "teachers" : undefined} value={draft[f]} onChange={(e) => setDraft({ ...draft, [f]: e.target.value })} />
                        : r[f]}</td>
                    ))}
                    <td>{r.source}</td>
                    <td>{r.sheet}: {r.row_number}</td>
                    <td className="error">{r.errors.join(". ")}</td>
                    <td>{!locked && (draft?.id === r.id ? <>
                      <button onClick={() => run(async () => {
                        await api(`/allocation/${current.id}/rows/${r.id}`, "PUT", Object.fromEntries(FIELDS.map((f) => [f, draft[f]])));
                        await reload();
                      })}>Save</button>{" "}
                      <button onClick={() => setDraft(null)}>Cancel</button>
                    </> : <>
                      <button onClick={() => setDraft(r)}>Edit</button>{" "}
                      <button onClick={() => remove([r.id])}>Delete</button>
                    </>)}</td>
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
