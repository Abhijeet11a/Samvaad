// One capability per document. Never put it in a URL, storage or the DOM.
let pending: Promise<string> | undefined
let token = ""
let dirty = false
let discarded = false

export function markDirty(value: boolean) { dirty = value }

async function start() {
  const response = await fetch("/api/session", {
    method:"POST", credentials:"omit", cache:"no-store", signal:AbortSignal.timeout(8000)
  })
  if (!response.ok) throw Error("Could not start a session. Try again shortly.")
  const data = await response.json()
  if (typeof data.token !== "string" || !data.token) throw Error("Invalid session response.")
  token = data.token
  return token
}

export async function apiFetch(path:string, options:RequestInit = {}) {
  if (!path.startsWith("/api/") || discarded) throw Error("Session closed. Reload to start again.")
  const key = await (pending ??= start().catch(error=>{ pending = undefined; throw error }))
  if (discarded) throw Error("Session closed.")
  const headers = new Headers(options.headers)
  headers.set("Authorization", "Bearer " + key)
  const response = await fetch(path, {...options, headers, credentials:"omit", cache:"no-store", redirect:"error"})
  if (response.status === 401 && response.headers.get("WWW-Authenticate") === "Bearer") {
    throw Error("Session expired. Copy your script and reload to start again.")
  }
  return response
}

export async function discardSession() {
  if (pending) {
    const response = await apiFetch("/api/session", {method:"DELETE",signal:AbortSignal.timeout(12000)})
    if (!response.ok) throw Error("Deletion failed. Try again.")
  }
  dirty = false
  discarded = true
  token = ""
  pending = undefined
}

if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", event=>{
    if (dirty) { event.preventDefault(); event.returnValue = true }
  })
  window.addEventListener("pagehide", ()=>{
    discarded = true
    if (token) void fetch("/api/discard", {method:"POST",keepalive:true,credentials:"omit",
      headers:{Authorization:"Bearer " + token}}).catch(()=>{})
    token = ""
    pending = undefined
  })
  window.addEventListener("pageshow", event=>{ if (event.persisted) location.reload() })
}
