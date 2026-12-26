import { useEffect, useState } from "react";
import { api } from "./api";

export default function VersionPicker({ value, onChange, reload }) {
  const [versions, setVersions] = useState([]);
  useEffect(() => {
    api("/timetable/list").then((r) => setVersions(r.versions)).catch(() => {});
  }, [reload]);
  return (
    <label className="inline">Timetable{" "}
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
        <option value="">Select a timetable…</option>
        {versions.map((v) => <option key={v.id} value={v.id}>#{v.id} {v.origin}{v.parent_id ? ` (from #${v.parent_id})` : ""}, {v.departments.join(", ")}{v.term ? `, ${v.term}` : ""}</option>)}
      </select>
      {value ? <> <button type="button" className="ghost" onClick={() => onChange(null)}>Clear</button></> : null}
    </label>
  );
}
