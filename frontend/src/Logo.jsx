export default function Logo({ size = 36 }) {
  const cells = [["#f2b84b", "#ffffff33", "#7cc6b5"], ["#ffffff33", "#ffffff", "#f2b84b"], ["#7cc6b5", "#ffffff33", "#ffffff"]];
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" role="img" aria-label="Smart Timetable logo">
      <rect width="48" height="48" rx="11" fill="#14495a" />
      <rect x="6" y="6" width="36" height="7" rx="3" fill="#ffffff22" />
      {cells.map((row, r) => row.map((fill, c) => <rect key={`${r}${c}`} x={8 + c * 11} y={17 + r * 8.5} width="9" height="6.5" rx="2" fill={fill} />))}
    </svg>
  );
}
