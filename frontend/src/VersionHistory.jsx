import { useEffect, useState } from "react";
import { api } from "./api";
import TimetableView from "./TimetableView";

const when = (iso) => new Date(iso + "Z").toLocaleString();

export default function VersionHistory({ onChanged }) {
  const [versions, setVersions] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/history").then((r) => setVersions(r.versions)).catch((e) => setError(e.message));
  }, []);

  async function view(v) {
    setError("");
    try {
      setOpen({ ...(await api(`/timetable/${v.id}`)), name: v.name });
    } catch (e) {
      setError(e.message);
    }
  }
  const refresh = async () => { setVersions((await api("/history")).versions); onChanged && onChanged(); };
  async function remove(v) {
    if (!window.confirm(`Delete ${v.name}? This cannot be undone.`)) return;
    try { await api(`/history/${v.id}`, "DELETE"); if (open?.id === v.id) setOpen(null); await refresh(); } catch (e) { setError(e.message); }
  }
  async function clearAll() {
    if (!window.confirm(`Delete all ${versions.length} saved timetables? This cannot be undone.`)) return;
    try { await api("/history", "DELETE"); setOpen(null); await refresh(); } catch (e) { setError(e.message); }
  }
  const print = (v) => view(v).then(() => setTimeout(() => window.print(), 300));

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {versions && versions.length === 0 && <p>No timetables yet. Every timetable you generate, adjust or fix is saved here automatically.</p>}
      {versions && versions.length > 0 && <p><button className="ghost danger" onClick={clearAll}>Clear All History</button></p>}
      {versions && versions.length > 0 && (
        <div className="table">
          <table>
            <thead><tr><th>Name</th><th>Type</th><th>Made from</th><th>Departments</th><th>Term</th><th>Created</th><th>Classes</th><th>Clashes</th><th>Actions</th></tr></thead>
            <tbody>
              {versions.map((v) => (
                <tr key={v.id}>
                  <td><strong>{v.name}</strong></td>
                  <td><span className={`badge ${v.type.split(" ")[0].toLowerCase()}`}>{v.type}</span></td>
                  <td>{v.parent_id ? `#${v.parent_id}` : "Allocation"}</td>
                  <td>{v.departments.join(", ")}</td>
                  <td>{v.term}</td>
                  <td>{when(v.created_at)}</td>
                  <td>{v.classes}</td>
                  <td>{v.clashes === 0 ? "none" : v.clashes}</td>
                  <td>
                    <button onClick={() => view(v)}>View</button>{" "}
                    {[["xlsx", "Excel"], ["csv", "CSV"], ["pdf", "PDF"]].map(([format, label]) => (
                      <span key={format}><a className="button" href={`/api/history/${v.id}/download?format=${format}`} download>Download {label}</a>{" "}</span>
                    ))}
                    <button onClick={() => print(v)}>Print</button>{" "}
                    <button className="ghost danger" onClick={() => remove(v)}>Delete</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && (
        <div className="print-area">
          <h3>{open.name}</h3>
          <TimetableView timetable={open} />
          <p className="no-print"><button onClick={() => setOpen(null)}>Close</button></p>
        </div>
      )}
    </>
  );
}
