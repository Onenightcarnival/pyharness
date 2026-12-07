export async function api(path, opts = {}) {
  const res = await fetch(`/api${path}`, { headers: { "content-type": "application/json" }, ...opts });
  if (!res.ok && res.status !== 204) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* non-JSON error body */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res;
}
export const json = async (path, opts) => (await api(path, opts)).json();
