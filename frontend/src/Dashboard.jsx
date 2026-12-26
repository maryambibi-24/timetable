import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import ClashCheck from "./ClashCheck";
import Logo from "./Logo";
import UniversitySettings from "./UniversitySettings";
import ClashResolution from "./ClashResolution";
import CrossCheck from "./CrossCheck";
import VersionHistory from "./VersionHistory";
import VersionPicker from "./VersionPicker";
import OffDays from "./OffDays";
import TimetableView from "./TimetableView";

const when = (iso) => new Date(iso + "Z").toLocaleString();

function durationProblem(r) {
  const [h, m, s] = [r.h, r.m, r.s].map((v) => Number(v || 0));
  if (![h, m, s].every(Number.isInteger) || Math.min(h, m, s) < 0) return "Use whole numbers.";
  if (m > 59 || s > 59 || h > 12) return "Minutes and seconds must be 0-59 and hours 0-12.";
  return h + m + s === 0 ? "Enter a class duration." : "";
}

const INTRO = {
  allocation: "Set up the university, then upload your allocation files, review the table and save it.",
  generation: "Generate a timetable from your saved allocation and set the off-days of each semester.",
  clash: "Find teacher, room and time clashes in a timetable and fix them in one step.",
  resolution: "Pick a clash and move one of its classes to a free place yourself.",
  history: "Every generated, adjusted and clash-fixed timetable is saved here. View it, download it as Excel, CSV or PDF, or print it.",
};

const PAGES = [["allocation", "Allocation"], ["generation", "Generation"], ["clash", "Clash Detection"], ["resolution", "Clash Resolution"], ["history", "Version History"]];

export default function Dashboard({ user, onLogout }) {
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [sheet, setSheet] = useState("");
  const [page, setPage] = useState("allocation");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const formRef = useRef(null);
  const [roomsText, setRoomsText] = useState("");
  const [roomsMessage, setRoomsMessage] = useState("");
  const [roomsError, setRoomsError] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(null);
  const [saveError, setSaveError] = useState("");
  const [timetable, setTimetable] = useState(null);
  const [alternativeCount, setAlternativeCount] = useState(3);
  const [generatedIds, setGeneratedIds] = useState([]);
  const [generationMessage, setGenerationMessage] = useState("");
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState("");

  useEffect(() => {
    api("/allocation/rooms").then((r) => setRoomsText(r.rooms.join("\n"))).catch(() => {});
    api("/allocation/saved").then((r) => setSaved(r.saved)).catch(() => {});
  }, []);

  const change = (next) => {
    setRows(next);
    setDirty(true);
  };
  const blankDuration = { h: "", m: "", s: "" };

  async function upload(e) {
    e.preventDefault();
    if (rows.length && !window.confirm("Uploading a new file replaces the table below, including your edits. Continue?")) return;
    const form = new FormData(e.target);
    setBusy(true);
    setError("");
    try {
      const result = await api("/allocation/upload", "POST", form);
      setData(result);
      setRows(result.rows.map((r, i) => ({ id: i, ...blankDuration, ...r })));
      setDirty(true);
      setSaveError("");
      setSheet("");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const edit = (id, column, value) =>
    change(rows.map((r) => (r.id === id ? { ...r, hall: r.hall && column !== data.room, cells: { ...r.cells, [column]: value } } : r)));
  const editDuration = (id, part, value) =>
    change(rows.map((r) => (r.id === id ? { ...r, [part]: value.replace(/\D/g, "").slice(0, 2) } : r)));

  async function saveRooms(e) {
    e.preventDefault();
    setRoomsError("");
    setRoomsMessage("");
    try {
      const list = (await api("/allocation/rooms", "PUT", { rooms: roomsText.split(/[\n,]+/) })).rooms;
      setRoomsText(list.join("\n"));
      let message = `Saved ${list.length} room(s).`;
      if (data) {  // only rows with an empty Room get a random room; filled rooms and halls are never touched
        const pick = () => list[Math.floor(Math.random() * list.length)];
        const todo = rows.filter((r) => !r.cells[data.room]).length;
        change(rows.map((r) => (r.cells[data.room] ? r : { ...r, cells: { ...r.cells, [data.room]: pick() } })));
        message += ` Assigned a room to ${todo} row(s) with an empty Room.`;
      }
      setRoomsMessage(message);
    } catch (err) {
      setRoomsError(err.message);
    }
  }

  function addRow() {
    const id = Math.max(-1, ...rows.map((r) => r.id)) + 1;
    change([...rows, { id, ...blankDuration, hall: false, sheet: "Added by you", row: 0, cells: Object.fromEntries(data.columns.map((c) => [c, ""])) }]);
    setSheet("");
  }

  const shown = rows.filter((r) => !sheet || r.sheet === sheet);
  const savedSheets = saved?.sheets || [];
  const sheetAvailable = !sheet || savedSheets.includes(sheet);
  const position = new Map(rows.map((r, i) => [r.id, i + 1]));
  const required = data ? Object.entries(data.core) : [];
  const problems = (r) => [...required.filter(([, c]) => !r.cells[c].trim()).map(([n]) => `${n} is empty`),
    ...(durationProblem(r) ? [durationProblem(r).replace(/\.$/, "").toLowerCase()] : [])];
  const emptyCount = rows.reduce((n, r) => n + required.filter(([, c]) => !r.cells[c]).length, 0);

  function removeShown() {
    if (!window.confirm(`Delete ${shown.length} row(s)?`)) return;
    const ids = new Set(shown.map((r) => r.id));
    change(rows.filter((r) => !ids.has(r.id)));
    setSheet("");
  }

  async function saveAllocation() {
    setSaveError("");
    const bad = shown.map((r) => [position.get(r.id), problems(r)]).filter(([, p]) => p.length);
    if (!shown.length) return setSaveError("There are no rows in the selected sheet to save.");
    if (bad.length) {
      const first = bad.slice(0, 3).map(([n, p]) => `Row ${n}: ${p.join(", ")}`).join("; ");
      return setSaveError(`${bad.length} row(s) need fixing before saving (highlighted in the table). ${first}`);
    }
    try {
      const result = await api("/allocation/save", "POST", {
        filename: data.filename, columns: data.columns, core: data.core, room: data.room,
        rows: shown.map((r) => ({ sheet: r.sheet, row: r.row, hall: r.hall, cells: r.cells,
          hours: Number(r.h || 0), minutes: Number(r.m || 0), seconds: Number(r.s || 0) })),
      });
      setSaved({ ...result, filename: data.filename, sheets: [...new Set(shown.map((r) => r.sheet))].sort() });
      setDirty(false);
    } catch (err) {
      setSaveError(err.message);
    }
  }

  function clearUpload() {
    if (rows.length && dirty && !window.confirm("Clear the uploaded table? Your unsaved edits will be lost.")) return;
    formRef.current?.reset();
    setData(null);
    setRows([]);
    setSheet("");
    setError("");
    setSaveError("");
    setDirty(false);
  }

  async function clearRooms() {
    if (!window.confirm("Clear all saved available rooms?")) return;
    try {
      await api("/allocation/rooms", "DELETE");
      setRoomsText("");
      setRoomsMessage("Rooms cleared.");
      setRoomsError("");
    } catch (err) {
      setRoomsError(err.message);
    }
  }

  async function clearSaved() {
    if (!window.confirm("Clear the saved allocation? Every timetable made from it is deleted too.")) return;
    try {
      await api("/allocation/saved", "DELETE");
      setSaved(null);
      setTimetable(null);
    } catch (err) {
      setError(err.message);
    }
  }

  async function showTimetable(id) {
    setGenError("");
    try {
      setTimetable(id ? await api(`/timetable/${id}`) : null);
    } catch (err) {
      setGenError(err.message);
    }
  }

  async function generate() {
    setGenerating(true);
    setGenError("");
    setGenerationMessage("");
    try {
      const result = await api("/timetable/generate", "POST", {
        sheet: sheet || null,
        alternatives_count: Number(alternativeCount),
      });
      setGeneratedIds(result.created);
      setTimetable(await api(`/timetable/${result.created[0]}`));
      const countMessage = result.created.length < result.requested
        ? `Generated ${result.created.length} of ${result.requested} requested distinct alternatives.`
        : `Generated ${result.created.length} distinct alternatives.`;
      const scheduleMessage = result.external_schedules.length
        ? ` External schedules used as fixed constraints: ${result.external_schedules.join(", ")}.`
        : "";
      setGenerationMessage(countMessage + scheduleMessage);
    } catch (err) {
      setGenError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="dashboard">
      <header>
        <button className="brand" aria-label="Smart Timetable: go back to the login page" onClick={() => window.confirm("Go back to the login page? You will be signed out.") && onLogout()}>
          <Logo size={34} /><span>Smart Timetable</span>
        </button>
        <nav aria-label="Main">
          {PAGES.map(([id, name]) => (
            <button key={id} aria-current={page === id ? "page" : undefined} onClick={() => setPage(id)}>{name}</button>
          ))}
        </nav>
        <span>{user.username} <button onClick={onLogout}>Sign out</button></span>
      </header>
      <main>
        <p className="page-intro">{INTRO[page]}</p>
        {page === "allocation" && (
          <>
        <section className="card">
          <h2>Allocation file upload</h2>
          <form className="record" onSubmit={upload} ref={formRef}>
            <label>Department Allocation File (Compulsory)
              <input name="file" type="file" accept=".xlsx,.xls,.csv,.pdf" required />
            </label>
            <label>Hall Allocation File (Optional)
              <input name="hall_file" type="file" accept=".xlsx,.xls,.csv,.pdf" />
            </label>
            <label>Department (used only where the file has none)
              <input name="department" placeholder="e.g. Computer Science" />
            </label>
            <button disabled={busy}>{busy ? "Reading files…" : "Upload Allocation File"}</button>
            <button type="button" className="ghost" onClick={clearUpload}>Clear</button>
          </form>
          <p>Accepted formats: Excel (.xlsx, .xls), CSV (.csv) and PDF (.pdf), for both files. The preview shows the rows exactly as they are in the file or files. Nothing is added or repeated, and a value the file does not state is left empty for you to fill in.</p>
          {error && <p className="error" role="alert">{error}</p>}
        </section>

        <UniversitySettings />

        <section className="card">
          <h2>Available rooms</h2>
          <form className="record" onSubmit={saveRooms}>
            <label>Room names or numbers, one per line
              <textarea rows="5" value={roomsText} onChange={(e) => setRoomsText(e.target.value)} placeholder={"Room 101\nRoom 102\nLab 1"} />
            </label>
            <button>Save Rooms</button>
            <button type="button" className="ghost" onClick={clearRooms}>Clear</button>
          </form>
          <p>Saving assigns a random room to every row whose Room cell is empty. Halls from the hall file are never replaced.</p>
          {roomsMessage && <p>{roomsMessage}</p>}
          {roomsError && <p className="error" role="alert">{roomsError}</p>}
        </section>

        {data && (
          <>
            <section className="card">
              <h2>Allocation preview, editing and class duration</h2>
              <p>
                {data.filename}: {rows.length} rows. Edit any cell, and enter each class's duration in hours, minutes and seconds in the last column.{" "}
                {emptyCount > 0 && `${emptyCount} empty Department, Semester, Subject or Teacher cells are highlighted.`}
              </p>
              {data.notes.map((n) => <p key={n}>{n}</p>)}
              <p className="toolbar">
                <button onClick={addRow}>Add new row</button>
                <label className="inline">Preview / timetable source sheet{" "}
                  <select value={sheet} aria-label="Preview and timetable source sheet" onChange={(e) => setSheet(e.target.value)}>
                  <option value="">All sheets</option>
                  {[...new Set(rows.map((r) => r.sheet))].map((s) => <option key={s}>{s}</option>)}
                  </select>
                </label>
                <button onClick={removeShown} disabled={!shown.length}>Delete shown rows</button>
              </p>
              <p>Choose a sheet to generate from only that sheet, or choose All sheets to use the whole allocation.</p>
              <div className="table">
                <table>
                  <thead>
                    <tr><th>#</th>{data.columns.map((c) => <th key={c}>{c}</th>)}<th>Class Duration</th><th>Source</th><th></th></tr>
                  </thead>
                  <tbody>
                    {shown.map((r) => (
                      <tr key={r.id}>
                        <td>{position.get(r.id)}</td>
                        {data.columns.map((c) => (
                          <td key={c} className={required.some(([, rc]) => rc === c) && !r.cells[c] ? "blank" : c === data.room && r.hall ? "hall" : ""}>
                            <input aria-label={c} value={r.cells[c]} onChange={(e) => edit(r.id, c, e.target.value)} />
                          </td>
                        ))}
                        <td className={`duration ${durationProblem(r) ? "blank" : ""}`}>
                          {[["h", "hours"], ["m", "minutes"], ["s", "seconds"]].map(([k, name]) => (
                            <label key={k} className="inline"><input aria-label={name} inputMode="numeric" placeholder="0" value={r[k]}
                              onChange={(e) => editDuration(r.id, k, e.target.value)} />{k}</label>
                          ))}
                        </td>
                        <td>{r.row ? `${r.sheet}, row ${r.row}` : r.sheet}</td>
                        <td><button onClick={() => change(rows.filter((x) => x.id !== r.id))}>Delete</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="card">
              <h2>Final save</h2>
              <p>Saving will include {shown.length} row(s) from {sheet ? `“${sheet}”` : "all sheets"}.</p>
              <p><button onClick={saveAllocation}>Save Allocation</button></p>
              {saveError && <p className="error" role="alert">{saveError}</p>}
              {dirty && <p>You have changes that are not saved yet.</p>}
            </section>
          </>
        )}
        {saved && (
          <p className="status">Last saved allocation: {saved.filename}, {saved.rows} rows, {when(saved.created_at)}. The timetable will use it.{" "}
            <button className="ghost danger" onClick={clearSaved}>Clear saved allocation</button></p>
        )}
          </>
        )}
        {page === "generation" && (
          <>
        {saved && (
          <section className="card">
            <h2>Department timetable</h2>
            <p>
              <label className="inline">Generate from{" "}
                <select value={sheet} aria-label="Timetable source sheet" onChange={(e) => setSheet(e.target.value)}>
                  <option value="">All sheets</option>
                  {sheet && !savedSheets.includes(sheet) && <option value={sheet} disabled>{sheet} (not in saved allocation)</option>}
                  {savedSheets.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </label>{" "}
              <label className="inline">Alternatives (1-4){" "}
                <input type="number" min="1" max="4" step="1" value={alternativeCount}
                  onChange={(e) => setAlternativeCount(e.target.value)} />
              </label>{" "}
              <button onClick={generate} disabled={generating || !sheetAvailable ||
                !Number.isInteger(Number(alternativeCount)) || Number(alternativeCount) < 1 || Number(alternativeCount) > 4}>
                {generating ? "Generating alternatives…" : "Generate Timetables"}
              </button>
            </p>
            <p>Generates distinct clash-free timetable alternatives from the last saved allocation ({saved.filename}, {saved.rows} rows){sheet ? `, sheet "${sheet}" only` : ", all sheets"}. Uploaded external teacher timetables are treated as fixed constraints.{dirty && " Your unsaved edits are not included."}</p>
            {!sheetAvailable && <p className="error" role="alert">This sheet is not in the saved allocation. Save the current allocation or choose a saved sheet before generating.</p>}
            {genError && <p className="error" role="alert">{genError}</p>}
            {generationMessage && <p role="status">{generationMessage}</p>}
            {timetable && timetable.set_id !== saved.id && <p>This timetable was made from an older saved allocation. Generate again to use the newest.</p>}
            {timetable && <p>Generated timetable source: {timetable.source_sheet || "All sheets"}.</p>}
            {generatedIds.length > 0 && (
              <p>
                <label className="inline">Choose a generated alternative{" "}
                  <select value={generatedIds.includes(timetable?.id) ? timetable.id : ""} onChange={(e) => showTimetable(Number(e.target.value))}>
                    {generatedIds.map((id, index) => <option key={id} value={id}>Alternative {index + 1} (#{id})</option>)}
                  </select>
                </label>
              </p>
            )}
            <p><VersionPicker value={timetable?.id} reload={timetable?.id} onChange={showTimetable} /></p>
            {timetable && <TimetableView timetable={timetable} />}
          </section>
        )}
        {timetable && (
          <section className="card">
            <h2>Off-days per semester</h2>
            <OffDays timetable={timetable} onShow={setTimetable} />
          </section>
        )}
            {!saved && !timetable && <section className="card"><p>Save an allocation on the Allocation page, then generate the timetable here.</p></section>}
          </>
        )}
        {page === "clash" && (
          <>
            <section className="card">
              <h2>Clash detection</h2>
              <ClashCheck selectedId={timetable?.id} />
            </section>
            <section className="card">
              <h2>Cross-department detection</h2>
              <CrossCheck />
            </section>
          </>
        )}
        {page === "resolution" && (
          <section className="card">
            <h2>Clash resolution</h2>
            <ClashResolution selectedId={timetable?.id} />
          </section>
        )}
        {page === "history" && (
          <section className="card">
            <h2>Version history</h2>
            <VersionHistory onChanged={() => setTimetable(null)} />
          </section>
        )}
      </main>
    </div>
  );
}
