import {useEffect, useRef, useState, type FormEvent} from "react"
import {CircleUserRound, MessageSquare, X} from "lucide-react"
import {accountRequest, publicStudio, readAccount, type Account} from "./session"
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

function AccountPanel({account,reload,reason}:{account?:Account,reload:()=>Promise<void>,reason:string}) {
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const [waiting,setWaiting] = useState(false)
  const [message,setMessage] = useState("")
  useEffect(()=>{
    if (!waiting || account?.signedIn) return
    const timer = window.setInterval(()=>{ if (!document.hidden) void reload() },5000)
    const stop = window.setTimeout(()=>setWaiting(false),120000)
    return ()=>{ window.clearInterval(timer); window.clearTimeout(stop) }
  },[waiting,account?.signedIn,reload])
  async function end(remove:boolean) {
    if (remove && !window.confirm("Permanently delete your account and linked feedback? A usage record remains to enforce the free limit. This cannot be undone.")) return
    setBusy(true)
    setError("")
    try {
      if (remove) await accountRequest("account","DELETE")
      else await accountRequest("logout","POST")
      setWaiting(false)
      setMessage(remove ? "Account deleted." : "Signed out.")
      await reload()
    } catch { setError("Could not confirm this change. Try again.") }
    finally { setBusy(false) }
  }
  if (!account) return <><p role="alert">Unable to check your allowance.</p><button className="outline" onClick={reload}>Try again</button></>
  const {remaining,limit,signedIn} = account
  return <>
    {message && <p role="status">{message}</p>}
    {waiting && signedIn && <p role="status">Signed in. Your work is still open. Retry when you’re ready.</p>}
    {reason && !waiting && !message && <p role="status">{reason}</p>}
    {account.unlimited ? <>
      <p className="allowance"><strong>Unlimited account words</strong></p>
      <p>Shared generation limits and request limits still apply.</p>
    </> : <>
    <p className="allowance"><strong>{remaining.toLocaleString()}</strong> of {limit.toLocaleString()} {signedIn?"account":"guest"} words left</p>
    <p>New recordings, retakes and AI tools use your allowance. Submitted work can count even if it fails or you cancel. Listening is free. Words don’t refill.</p>
    </>}
    {signedIn ? <>
      <p>Signing out keeps this temporary studio open. On a shared device, delete your session before leaving.</p>
      <div className="account-options">
        <button className="outline" disabled={busy} onClick={()=>end(false)}>Sign out</button>
        <button disabled={busy} onClick={()=>end(true)}>Delete account</button>
      </div>
    </> : <>
      <p>Sign in for a separate lifetime allowance of {account.accountLimit.toLocaleString()} free words. Google opens in another tab. Come back here to keep working on this script.</p>
      <a className="outline google-login" href="/api/auth/google" target="_blank" rel="noopener noreferrer"
        onClick={()=>{setWaiting(true);setMessage("")}}>Sign in with Google</a>
      {waiting && <p role="status">Waiting for Google sign-in…</p>}
    </>}
    {error && <p role="alert">{error}</p>}
  </>
}

export function useAccount() {
  const [account,setAccount] = useState<Account>()
  const [panel,setPanel] = useState<"feedback"|"account">()
  const [reason,setReason] = useState("")
  const dialog = useRef<HTMLDialogElement>(null)
  const reload = useRef(async()=>{
    if (!publicStudio) return
    try { setAccount(await readAccount()) }
    catch { setAccount(undefined) }
  }).current
  useEffect(()=>{
    if (!publicStudio) return
    function quota(e:Event) {
      setReason((e as CustomEvent<string>).detail)
      setPanel("account")
      void reload()
    }
    window.addEventListener("focus",reload)
    window.addEventListener("samvaad-quota",quota)
    return ()=>{
      window.removeEventListener("focus",reload)
      window.removeEventListener("samvaad-quota",quota)
    }
  },[reload])
  useEffect(()=>{
    const node = dialog.current
    if (!node || !panel) return
    node.showModal()
    return ()=>node.close()
  },[panel])
  const label = account ? (account.signedIn ? "Account" : "Sign in") : "Free allowance"
  const button = publicStudio && <button type="button" className="account-toggle" aria-label={label}
    onClick={()=>{setReason("");setPanel("account");void reload()}}><CircleUserRound/><span>{label}</span></button>
  const feedback = publicStudio && <button type="button" className="feedback-toggle" aria-label="Feedback"
    onClick={()=>setPanel("feedback")}><MessageSquare/><span>Feedback</span></button>
  const modal = panel && <dialog className="info account-dialog" ref={dialog} aria-labelledby="account-title"
    onCancel={()=>setPanel(undefined)}>
    <button aria-label="Close" type="button" onClick={()=>setPanel(undefined)}><X/></button>
    <h2 id="account-title">{panel==="feedback"?"Share feedback":account?.signedIn?"Your account":"Free allowance"}</h2>
    {panel==="feedback" ? <Feedback/> : <AccountPanel account={account} reload={reload} reason={reason}/>}
  </dialog>
  return {account,button,feedback,modal,reload}
}
