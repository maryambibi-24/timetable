import { useEffect, useState } from "react";
import { api } from "./api";
import { ClashTable, Moves } from "./ClashCheck";
import TimetableView from "./TimetableView";
import VersionPicker from "./VersionPicker";

export default function ClashResolution({ selectedId }) {
  const [id, setId] = useState(selectedId ?? null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => { setId(selectedId ?? null); setResult(null); }, [selectedId]);
  const clear = () => { setId(null); setResult(null); setError(""); };

  async function fix() {
    setBusy(true);
    setError("");
    try {
      const fixed = await api("/resolution/fix_all", "POST", { timetable_id: id });
      if (fixed.id) {
        const schedules = await api("/external-schedules");
        const [timetable, report] = await Promise.all([
          api(`/timetable/${fixed.id}`),
          api("/clash/check", "POST", {
            timetable_ids: [fixed.id], external_schedule_ids: schedules.map((schedule) => schedule.id),
          }),
        ]);
        setResult({ from: id, ...fixed, timetable, report });
        setId(fixed.id);
      } else {
        setResult({ from: id, ...fixed });
      }
      setReload(reload + 1);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <VersionPicker value={id} reload={reload} onChange={(v) => { setId(v); setResult(null); }} />
      <p>
        <button onClick={fix} disabled={busy || !id}>{busy ? "Fixing…" : "Fix Clashes and Generate New Timetable"}</button>{" "}
        <button className="ghost" onClick={clear}>Clear</button>
      </p>
      <p>Every teacher, room and time clash in the chosen timetable is fixed automatically and saved as a new timetable. The original is kept.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {result && (result.id ? (
        <>
          <p><strong>New timetable #{result.id} was generated from #{result.from}. {result.before - result.after} of {result.before} clash(es) fixed{result.after ? `, ${result.after} could not be fixed` : ", none left"}.</strong></p>
          <p><strong>{result.report.clashes.length === 0 ? "Verified: no teacher, room or time clashes remain." : `${result.report.clashes.length} clash(es) remain after fixing.`}</strong></p>
          {result.report.external_schedules?.length > 0 && <p>Checked against: {result.report.external_schedules.join(", ")}.</p>}
          {result.report.clashes.length > 0 && <ClashTable clashes={result.report.clashes} />}
          <Moves moves={result.moves} />
          <h3>Corrected timetable #{result.timetable.id}</h3>
          <TimetableView timetable={result.timetable} />
        </>
      ) : <p><strong>{result.before === 0 ? `Timetable #${result.from} has no clashes, so nothing was changed.` : "No clash could be fixed automatically."}</strong></p>)}
    </>
  );
}
