import { randomId } from "./randomId.ts"
import { timed, checkAbort } from "./deadline.ts"
// One capability per document. Never put it in a URL, storage or the DOM.
let pending: Promise<string> | undefined
let token = ""
let dirty = false
let discarded = false

// The hosted entry point emits this marker only when its public API is enabled.
// The server still authorizes every request independently.
export const publicStudio = typeof document !== "undefined" &&
  document.querySelector<HTMLMetaElement>('meta[name="samvaad-mode"]')?.content === "public"
export const authPaused = typeof document !== "undefined" && !!document.querySelector('meta[name="auth-paused"]')
const credentials = publicStudio ? "same-origin" : "omit"
export type Account = {signedIn:boolean, email?:string, provider?:"email"|"google", emailAuth?:boolean, unlimited?:boolean, remaining:number, limit:number, accountLimit:number}
let checking:Promise<Account>|undefined
let initialized = false

export async function accountRequest(path:"account"|"feedback"|"logout"|"auth/register"|"auth/login"|"auth/forgot"|"auth/verify"|"auth/reset", method:"GET"|"DELETE"|"POST", data?:object) {
  if (!publicStudio) throw Error("This service is unavailable in this preview.")
  const headers = new Headers()
  if (method === "POST") headers.set("Idempotency-Key",randomId())
  if (data) headers.set("Content-Type","application/json")
  return timed(12000, undefined, async signal=>{
    const response = await fetch("/api/"+path,{method,headers,credentials,redirect:"error",cache:"no-store",
      signal,body:data && JSON.stringify(data)})
    const result = await response.json().catch(()=>null)
    if (!response.ok || !result || (method!=="GET" && result.ok!==true)) {
      throw Error(typeof result?.detail==="string" ? result.detail : "Could not complete this request. Please try again.")
    }
    return result
  })
}

export function readAccount(fresh=false):Promise<Account> {
  // A request already in flight may still reflect the guest cookie from before login.
  if (fresh && checking) return checking.then(()=>readAccount(),()=>readAccount())
  return checking ??= accountRequest("account","GET").then(data=>{
    if ((data.email !== undefined && (data.signedIn !== true || typeof data.email !== "string" || data.email.length>254)) ||
        (data.unlimited !== undefined && (data.unlimited !== true || data.signedIn !== true)) ||
        typeof data.signedIn !== "boolean" || !Number.isSafeInteger(data.remaining) ||
        !Number.isSafeInteger(data.accountLimit) || data.accountLimit<1 || !Number.isSafeInteger(data.limit) || data.remaining<0 || data.remaining>data.limit) {
      throw Error("Could not confirm your free allowance.")
    }
    initialized = true
    return data
  }).finally(()=>{checking=undefined})
}

export function markDirty(value: boolean) { dirty = value }

async function start() {
  if (publicStudio && !initialized) await readAccount()
  return timed(8000, undefined, async signal=>{
    const response = await fetch("/api/session", {
      method:"POST", credentials, redirect:"error", cache:"no-store", signal,
      headers:publicStudio ? {"Idempotency-Key":randomId()} : undefined
    })
    if (response.status===429) throw Error("Studio session limit reached. Close unused Samvaad tabs and try again.")
    if (!response.ok) throw Error("Could not start a session. Try again shortly.")
    const data = await response.json()
    if (typeof data.token !== "string" || !data.token) throw Error("Invalid session response.")
    token = data.token
    return token
  })
}

// Account and session setup have their own deadlines. Do not charge this time
// against the first status or catalog request on a slow connection.
function sessionKey() {
  return pending ??= start().catch(error=>{ pending = undefined; throw error })
}

export async function ensureSession() {
  if (discarded) throw Error("Session closed. Reload to start again.")
  await sessionKey()
}

export async function apiFetch(path:string, options:RequestInit = {}) {
  if (!path.startsWith("/api/") || discarded) throw Error("Session closed. Reload to start again.")
  checkAbort(options.signal)
  const key = await sessionKey()
  checkAbort(options.signal)
  if (discarded) throw Error("Session closed.")
  const headers = new Headers(options.headers)
  headers.set("Authorization", "Bearer " + key)
  if (publicStudio && options.method==="POST") headers.set("Idempotency-Key",randomId())
  const response = await fetch(path, {...options, headers, credentials, cache:"no-store", redirect:"error"})
  if (response.status === 401 && response.headers.get("WWW-Authenticate") === "Bearer") {
    throw Error("Session expired. Copy your script and reload to start again.")
  }
  if (publicStudio && response.headers.get("X-Samvaad-Quota")==="exceeded") {
    const result = await response.clone().json().catch(()=>null)
    if (typeof result?.detail==="string") {
      window.dispatchEvent(new CustomEvent("samvaad-quota",{detail:result.detail}))
    }
  }
  return response
}

export async function discardSession() {
  if (pending) {
    await timed(12000, undefined, async signal=>{
      const response = await apiFetch("/api/session", {method:"DELETE",signal})
      if (!response.ok) throw Error("Deletion failed. Try again.")
    })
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
    if (token) void fetch("/api/discard", {method:"POST",keepalive:true,credentials,redirect:"error",
      headers:{Authorization:"Bearer " + token,...(publicStudio ? {"Idempotency-Key":randomId()} : {})}}).catch(()=>{})
    token = ""
    pending = undefined
  })
  window.addEventListener("pageshow", event=>{ if (event.persisted) location.reload() })
}
