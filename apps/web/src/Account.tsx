import { randomId } from "./randomId.ts"
import {useEffect, useLayoutEffect, useRef, useState, type FormEvent} from "react"
import {CircleUserRound, LogOut, MessageSquare, Trash2, UserRoundCog, X} from "lucide-react"
import {authPaused, markDirty, accountRequest, publicStudio, readAccount, type Account} from "./session"
import "./account.css"

function Feedback() {
  const [state,setState] = useState<"editing"|"sending"|"sent">("editing")
  const [error,setError] = useState("")
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (state!=="editing") return
    const form = new FormData(event.currentTarget)
    const message = String(form.get("message") ?? "").trim()
    const contact = String(form.get("contact") ?? "").trim()
    if (!message) { setError("Add a message before sending."); return }
    setState("sending")
    setError("")
    try {
      await accountRequest("feedback","POST",{category:form.get("category"),message,contact})
      setState("sent")
    } catch (e) {
      setError(e instanceof TypeError ? "Could not reach Samvaad. Check your connection." : (e as Error).message)
      setState("editing")
    }
  }
  return state==="sent" ? <p role="status">Thank you. Your feedback was sent privately to the Samvaad team.</p> :
    <form onSubmit={submit}>
      <fieldset disabled={state==="sending"}>
        <label>Category<select name="category">
          <option value="idea">Suggestion</option><option value="bug">Report a problem</option><option value="other">Other</option>
        </select></label>
        <label>Message<textarea required name="message" maxLength={2000} rows={4} placeholder="What could we improve?" /></label>
        <label>Contact (optional)<input name="contact" autoComplete="off" maxLength={254} placeholder="Email or another way to reach you" /></label>
        <small>Only the Samvaad team can read this. We keep feedback for 30 days. Leave out scripts and sensitive details.</small>
        {error && <p role="alert">{error}</p>}
        <button className="primary" type="submit">{state==="sending"?"Sending…":"Send feedback"}</button>
      </fieldset>
    </form>
}

export function AccountPage({account,reload,reason,checked}:{account?:Account,reload:()=>Promise<boolean>,reason:string,checked:boolean}) {
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const title = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(()=>{
    const previous = document.title
    document.title = "Account · Samvaad"
    title.current?.focus({preventScroll:true})
    return ()=>{ document.title = previous }
  },[account?.signedIn])
  async function end(remove:boolean, switching=false) {
    if (!remove && !window.confirm("This closes temporary studios in this browser. Save your script and download audio first. Continue?")) return
    if (remove && !window.confirm("Permanently delete your account and linked feedback and close temporary studios? A usage record remains to enforce the free limit. This cannot be undone.")) return
    setBusy(true)
    setError("")
    try {
      if (remove) await accountRequest("account","DELETE")
      else await accountRequest("logout","POST")
      markDirty(false)
      try { localStorage.setItem("samvaad-closed", randomId()) } catch { /* Server revoked access. */ }
      window.location.replace(switching ? (account?.emailAuth ? "/login" : "/api/auth/google") : "/")
    } catch { setError("Could not confirm this change. Try again.") }
    finally { setBusy(false) }
  }
  if (!account?.signedIn) return !account && checked ?
    <><p role="alert">Unable to check your account.</p><button className="outline" onClick={()=>void reload()}>Try again</button></> :
    <p role="status">Checking your account…</p>
  const {remaining,limit,email,unlimited} = account
  return <section className="account-page" aria-labelledby="profile-title">
    <h1 id="profile-title" tabIndex={-1} ref={title}>Your <em>account</em></h1>
    {email ? <p className="profile-email">Signed in with {account.provider==="email"?"email and password":"Google"}<strong>{email}</strong></p> :
      <p>To display your email, choose Switch account and sign in again.</p>}
    {reason && <p role="status">{reason}</p>}
    <div className="account-balance">
      <p className="allowance">{unlimited ? <strong>Unlimited account words and dubs</strong> :
        <><strong>{remaining.toLocaleString()}</strong> of {limit.toLocaleString()} account words left</>}</p>
      {!unlimited && <progress aria-label="Account words remaining" value={remaining} max={limit}/>}
      <p>{unlimited ? "Shared generation limits still apply." :
        "Your lifetime account allowance is separate from your guest words. Signing in again won’t refill it."}</p>
    </div>
    <div className="account-actions" role="group" aria-label="Account actions">
      <div className="account-options">
        {(!authPaused || account.emailAuth) && <button disabled={busy} onClick={()=>end(false,true)}>
          <UserRoundCog aria-hidden="true"/>Switch account
        </button>}
        <button disabled={busy} onClick={()=>end(false)}><LogOut aria-hidden="true"/>Sign out</button>
      </div>
      <p>Save your work first. Switching or signing out closes temporary studios in this browser.</p>
      <div className="account-danger">
        <button disabled={busy} onClick={()=>end(true)}><Trash2 aria-hidden="true"/>Delete account</button>
      </div>
    </div>
    {error && <p role="alert">{error}</p>}
  </section>
}

export function useAccount(navigate:(path:string)=>void, path:string) {
  const [account,setAccount] = useState<Account>()
  const [checked,setChecked] = useState(false)
  const [panel,setPanel] = useState(false)
  const [reason,setReason] = useState("")
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(()=>{
    if (path!=="/login" && path!=="/account") setReason("")
    if (path==="/account" && (account?.signedIn===false || !publicStudio)) {
      history.replaceState(null,"","/login")
      navigate("/login")
    }
  },[account?.signedIn,path,navigate])
  const reload = useRef(async(fresh=false)=>{
    if (!publicStudio) return false
    try {
      const next = await readAccount(fresh)
      setAccount(next)
      return next.signedIn
    }
    catch { setAccount(undefined); return false }
    finally { setChecked(true) }
  }).current
  useEffect(()=>{
    if (!publicStudio) return
    function quota(e:Event) {
      setReason((e as CustomEvent<string>).detail)
      navigate(account?.signedIn ? "/account" : "/login")
      void reload()
    }
    function sessionChanged(event:StorageEvent) {
      if (event.key==="samvaad-signed-in") void reload(true)
      if (event.key==="samvaad-closed") { markDirty(false); window.location.replace("/") }
    }
    function visible() { if (!document.hidden) void reload() }
    document.addEventListener("visibilitychange",visible)
    window.addEventListener("storage",sessionChanged)
    window.addEventListener("focus",visible)
    window.addEventListener("samvaad-quota",quota)
    return ()=>{
      document.removeEventListener("visibilitychange",visible)
      window.removeEventListener("storage",sessionChanged)
      window.removeEventListener("focus",visible)
      window.removeEventListener("samvaad-quota",quota)
    }
  },[reload,navigate,account?.signedIn])
  useEffect(()=>{
    const node = dialog.current
    if (!node || !panel) return
    if (typeof node.showModal==="function") node.showModal()
    else node.setAttribute("open","")
    return ()=>node.close?.()
  },[panel])
  const label = account ? account.signedIn ? "Account" : "Log in" : checked ? "Retry" : "…"
  const button = publicStudio && <button type="button" className="account-toggle" aria-label={label}
    disabled={!checked} onClick={()=>{
      if (!account) { void reload(); return }
      navigate(account.signedIn ? "/account" : "/login")
      void reload()
    }}><CircleUserRound/><span>{label}</span></button>
  const feedback = publicStudio && <button type="button" className="feedback-toggle" aria-label="Feedback"
    onClick={()=>setPanel(true)}><MessageSquare/><span>Feedback</span></button>
  const modal = panel && <dialog className="info account-dialog" ref={dialog} aria-labelledby="feedback-title"
    onCancel={()=>setPanel(false)}>
    <button aria-label="Close" type="button" onClick={()=>setPanel(false)}><X/></button>
    <h2 id="feedback-title">Share feedback</h2>
    <Feedback/>
  </dialog>
  return {account,button,feedback,modal,reload,checked,reason}
}
