import { useEffect, useState } from "react";
import { api } from "./api";

const ref = (key, label, source, optional) => ({ key, label, source, optional });
const text = (key, label) => ({ key, label });
const num = (key, label, value) => ({ key, label, type: "number", value });
const list = (key, label, options) => ({ key, label, options });
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const department = ref("department_id", "Department", "departments");

export const SCREENS = {
  departments: ["Departments", [text("code", "Code"), text("name", "Name")]],
  programs: ["Programs", [department, text("code", "Code"), text("name", "Name")]],
  terms: ["Terms", [text("name", "Term name")]],
  sections: ["Sections", [ref("program_id", "Program", "programs"), ref("term_id", "Term", "terms"),
    num("semester", "Semester", 1), text("name", "Section"), num("size", "Students", 0)]],
  teachers: ["Teachers", [department, text("code", "Code"), text("name", "Name")]],
  courses: ["Courses", [department, text("code", "Code"), text("title", "Title"),
    num("theory_hours", "Theory credit hours", 3), num("lab_hours", "Lab credit hours", 0)]],
  rooms: ["Rooms and labs", [text("name", "Room"),
    list("kind", "Type", [["classroom", "Classroom"], ["lab", "Laboratory"]]), num("capacity", "Capacity", 40)]],
  unavailability: ["Unavailable times", [ref("teacher_id", "Teacher", "teachers", true),
    ref("room_id", "Room", "rooms", true), list("day", "Day", DAYS.map((d, i) => [i, d])),
    { key: "start", label: "From", type: "time" }, { key: "end", label: "To", type: "time" }]],
};

export default function Manage({ screen }) {
  const [title, fields] = SCREENS[screen];
  const [rows, setRows] = useState([]);
  const [refs, setRefs] = useState({});
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      setRows(await api(`/${screen}`));
      const sources = fields.filter((f) => f.source).map((f) => f.source);
      const lists = await Promise.all(sources.map((s) => api(`/${s}`)));
      setRefs(Object.fromEntries(sources.map((s, i) => [s, lists[i]])));
    } catch (e) {
      setError(e.message);
    }
  };
  useEffect(() => { load(); }, []);

  const choices = (f) =>
    f.source ? (refs[f.source] || []).map((r) => [r.id, r.name || r.code]) : f.options;

  const show = (f, value) =>
    f.source || f.options ? choices(f).find(([v]) => v === value)?.[1] ?? "" : value;

  async function save(e) {
    e.preventDefault();
    const form = e.target;
    const values = Object.fromEntries(new FormData(form));
    fields.forEach((f) => { if (f.optional && !values[f.key]) values[f.key] = null; });
    try {
      await api(editing ? `/${screen}/${editing.id}` : `/${screen}`, editing ? "PUT" : "POST", values);
      setError("");
      setEditing(null);
      form.reset();
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function remove(row) {
    if (!window.confirm("Delete this record?")) return;
    try {
      await api(`/${screen}/${row.id}`, "DELETE");
      setError("");
      setEditing(null);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <h1>{title}</h1>
      <form className="record" key={editing?.id ?? "new"} onSubmit={save}>
        {fields.map((f) => (
          <label key={f.key}>{f.label}
            {f.source || f.options ? (
              <select name={f.key} required={!f.optional} defaultValue={editing?.[f.key] ?? ""}
                // options load after the first render, so remount to apply the saved value
                key={choices(f).length}>
                <option value="">Select…</option>
                {choices(f).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            ) : (
              <input name={f.key} type={f.type || "text"} required min={f.type === "number" ? 0 : undefined}
                defaultValue={editing?.[f.key] ?? f.value ?? ""} />
            )}
          </label>
        ))}
        <button>{editing ? "Save changes" : "Add"}</button>
        {editing && <button type="button" onClick={() => setEditing(null)}>Cancel</button>}
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="table">
        <table>
          <thead>
            <tr>{fields.map((f) => <th key={f.key}>{f.label}</th>)}<th>Actions</th></tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                {fields.map((f) => <td key={f.key}>{show(f, row[f.key])}</td>)}
                <td>
                  <button onClick={() => setEditing(row)}>Edit</button>{" "}
                  <button onClick={() => remove(row)}>Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && <p>No records yet. Use the form to add the first one.</p>}
    </>
  );
}
