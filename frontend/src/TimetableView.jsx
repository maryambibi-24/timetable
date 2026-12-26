export const clock = (sec) => {  // 12-hour clock, for example 1:00 PM; seconds appear only when they are not zero
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
  return `${h % 12 || 12}:${String(m).padStart(2, "0")}${s ? ":" + String(s).padStart(2, "0") : ""} ${h < 12 ? "AM" : "PM"}`;
};

export default function TimetableView({ timetable }) {
  const cols = timetable.working_days || timetable.days.map((_, i) => i);
  return timetable.departments.map((dep) => {
    const starts = [...new Set(dep.entries.map((e) => e.start))].sort((a, b) => a - b);
    return (
      <div key={dep.name}>
        <h3>{dep.name} department{timetable.settings?.term ? `, ${timetable.settings.term}` : ""}: all semesters</h3>
        <div className="table">
          <table className="tt">
            <thead><tr><th>Time</th>{cols.map((d) => <th key={d}>{timetable.days[d]}</th>)}</tr></thead>
            <tbody>
              {starts.map((start) => (
                <tr key={start}>
                  <th scope="row">{clock(start)}</th>
                  {cols.map((day) => (
                    <td key={day}>
                      {dep.entries.filter((e) => e.day === day && e.start === start).map((e, i) => (
                        <div className="block" key={i}>
                          {e.semester} - {e.subject} - {e.teacher}{e.room && ` - ${e.room}`}
                          <br /><small>{clock(e.start)} to {clock(e.end)}</small>
                        </div>
                      ))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  });
}
