export async function api(path, method = "GET", body) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body && !(body instanceof FormData) ? { "Content-Type": "application/json" } : undefined,
    body: body instanceof FormData ? body : body && JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => `${d.loc.slice(1).join(" ")}: ${d.msg}`).join(". ")
      : data.detail;
    throw new Error(detail || "Cannot reach the server. Check that the backend is running.");
  }
  return data;
}
