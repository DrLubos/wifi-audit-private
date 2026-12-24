// The reason of a failed api response: {"detail": ...}, a string or FastAPI's
// validation list; else the status.
export async function detail(res) {
  try {
    const d = (await res.json())?.detail;
    return typeof d === "string" ? d : d ? JSON.stringify(d) : `HTTP ${res.status}`;
  } catch {
    return `HTTP ${res.status}`;
  }
}
