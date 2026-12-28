import {useEffect, useLayoutEffect, useRef, useState, type FormEvent, type MouseEvent, type ReactNode} from "react"
import {ArrowLeft, Eye, EyeOff, Moon, Sun} from "lucide-react"
import {Wordmark} from "./Landing"
import {accountRequest, authPaused, publicStudio, type Account} from "./session"
import "@fontsource-variable/newsreader/wght-italic.css"
import "./auth.css"

const routes = {
  "/login":["Welcome","back","Log in to your Samvaad studio.","Log in","auth/login"],
  "/create-account":["Create an","account","Get a separate free word allowance for your scripts.","Create account","auth/register"],
  "/forgot-password":["Forgot your","password?","Enter your Samvaad email to request a reset link.","Send reset link","auth/forgot"],
  "/verify-email":["Verify your","email","Enter the Samvaad password you chose when signing up.","Verify email","auth/verify"],
  "/reset-password":["Reset your","password","Choose a new password for your Samvaad account.","Reset password","auth/reset"]
} as const
type Route = keyof typeof routes
export function authRoute(path:string) {
  return Object.prototype.hasOwnProperty.call(routes,path) ? path as Route : undefined
}

// Remove email fragments before React mounts. Keep them out of form fields and storage.
function takeToken() {
  if (!["/verify-email","/reset-password"].includes(location.pathname)) return ""
  const value = location.hash.slice(1)
  history.replaceState(null,"",location.pathname)
  return /^[\w-]{43}$/.test(value) ? value : ""
}
let initialToken = takeToken()

function GoogleMark() {
  return <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20">
    <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.76h3.56c2.08-1.92 3.28-4.74 3.28-8.09Z"/>
    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.56-2.76c-.99.66-2.25 1.05-3.72 1.05-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23Z"/>
    <path fill="#FBBC05" d="M5.84 14.1a6.62 6.62 0 0 1 0-4.2V7.06H2.18a11 11 0 0 0 0 9.88l3.66-2.84Z"/>
    <path fill="#EA4335" d="M12 5.37c1.62 0 3.06.56 4.2 1.64l3.15-3.15A10.56 10.56 0 0 0 12 1a11 11 0 0 0-9.82 6.06L5.84 9.9C6.71 7.3 9.14 5.37 12 5.37Z"/>
  </svg>
}

type ShellProps = {navigate:(url:string)=>void, light:boolean, onTheme:()=>void}
type Props = ShellProps & {route:Route, account?:Account, reload:(fresh?:boolean)=>Promise<boolean>, reason?:string}
export function AuthPage({route,navigate,light,onTheme,account,reload,reason}:Props) {
  const [start,end,subtitle,action,endpoint] = routes[route]
  const signup = route==="/create-account"
  const login = route==="/login"
  const forgot = route==="/forgot-password"
  const reset = route==="/reset-password"
  const entry = login || signup
  const proof = reset || route==="/verify-email"
  const [visible,setVisible] = useState(false)
  const [busy,setBusy] = useState(false)
  const [checked,setChecked] = useState(false)
  const [waiting,setWaiting] = useState(false)
  const [error,setError] = useState("")
  const [done,setDone] = useState("")
  const [recipient,setRecipient] = useState({name:"",email:""})
  const heading = useRef<HTMLHeadingElement>(null)
  const [token,setToken] = useState(initialToken)
  const enabled = account?.emailAuth===true && !account.signedIn

  useLayoutEffect(()=>{
    initialToken = ""
    const previous = document.title
    document.title = action+" · Samvaad"
    return ()=>{ document.title = previous }
  },[action])
  const checking = entry && publicStudio && ((!account && !checked) || account?.signedIn)
  useLayoutEffect(()=>{ heading.current?.focus({preventScroll:true}) },[checking,done])
  useEffect(()=>{
    if (publicStudio && !account) void reload().then(()=>setChecked(true))
  },[account,reload])
  useEffect(()=>{
    if (!waiting || account?.signedIn) return
    const timer = window.setInterval(()=>{ if (!document.hidden) void reload() },5000)
    const stop = window.setTimeout(()=>setWaiting(false),120000)
    return ()=>{ window.clearInterval(timer); window.clearTimeout(stop) }
  },[waiting,account?.signedIn,reload])
  useEffect(()=>{
    if (entry && account?.signedIn) {
      history.replaceState(null,"","/")
      navigate("/")
    }
  },[entry,account?.signedIn,navigate])

  function follow(e:MouseEvent<HTMLAnchorElement>) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
    e.preventDefault()
    navigate(e.currentTarget.pathname)
  }
  async function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (busy || !enabled) return
    const form = e.currentTarget
    const data = new FormData(form)
    const name = String(data.get("name") ?? "").trim()
    const email = String(data.get("email") ?? "").trim()
    const password = String(data.get("password") ?? "")
    const code = token || String(data.get("code") ?? "").trim()
    if (proof && !/^[A-Za-z0-9_-]{43}$/.test(code)) return setError("Paste the complete code from your latest email.")
    if (Array.from(name).length>80) return setError("Use up to 80 characters for your name.")
    if (!forgot && (Array.from(password).length<15 || Array.from(password).length>128))
      return setError("Use 15 to 128 characters for your Samvaad password.")
    setBusy(true)
    setError("")
    try {
      await accountRequest(endpoint,"POST",forgot ? {email} : entry ?
        {email,password,...(signup && name ? {name} : {})} : {token:code,password})
      if (login) {
        if (await reload(true)) {
          try { localStorage.setItem("samvaad-signed-in", String(Date.now())) } catch { /* Other tabs refresh on focus. */ }
        } else if (form.isConnected) setError("Could not confirm sign-in. Check that cookies are enabled and try again.")
        return
      }
      if (!form.isConnected) return
      form.reset()
      setVisible(false)
      setToken("")
      if (forgot || signup) {
        setRecipient({name,email})
        setDone(forgot ? "If this email matches a password account, look for a reset link in your inbox. It expires in 30 minutes." :
          "If this email is eligible, look for a verification link in your inbox. Use it within 24 hours with the password you just chose.")
      } else {
        setDone(reset ? "Password updated. Log in again with your new password." : "Email verified. You can now log in.")
        void reload()
      }
    } catch (err) {
      setError(err instanceof TypeError || err instanceof DOMException ? "Could not reach Samvaad. Please try again." : (err as Error).message)
    } finally { setBusy(false) }
  }

  const terms = <a href="/terms" onClick={follow}>Terms</a>
  if (checking)
    return <div className="auth"><p className="auth-body" role="status">Checking your account…</p></div>
  return <AuthShell navigate={navigate} light={light} onTheme={onTheme}>
      <h1 tabIndex={-1} ref={heading}>{done && (forgot || signup) ? <>Check your <em>email</em></> : <>{start} <em>{end}</em></>}</h1>
      {reason && <p role="status">{reason}</p>}
      {done ? <>
        <p role="status">{done}</p>
        {(signup || forgot) && <>
          <a className="auth-submit" href={signup?"/verify-email":"/reset-password"} onClick={follow}>
            {signup?"Enter verification code":"Enter reset code"}
          </a>
          <small>Nothing yet? Check spam or try again in a few minutes. Only the latest email works.</small>
          <button className="auth-retry" type="button" onClick={()=>setDone("")}>
            {signup?"Resend verification email":"Request another link"}
          </button>
        </>}
      </> : <>
        <p>{signup && recipient.email ? "Enter your password again to request a new verification code." : subtitle}</p>
        {entry && (publicStudio && !authPaused ? <>
          <a className="google-auth" href="/api/auth/google" target="_blank" rel="noopener noreferrer"
            aria-label="Continue with Google (opens in a new tab)" onClick={()=>setWaiting(true)}>
            <GoogleMark/>Continue with Google
          </a>
          {waiting && <p role="status">Finish signing in with Google, then return to this tab.</p>}
          {enabled && <div className="auth-divider">or with email</div>}
        </> : <p role="status">Google sign-in is unavailable.</p>)}
        {account?.signedIn ? <p role="status">Sign out from <a href="/account" onClick={follow}>Account</a> first. Then reopen the email or paste your code.</p> :
          entry && account && !enabled ? null : <form onSubmit={submit} method="post">
            <fieldset disabled={!enabled || busy}>
              {signup && <div><label htmlFor="auth-name">Name <span>(optional)</span></label>
                <input id="auth-name" name="name" autoComplete="name" defaultValue={recipient.name} placeholder="Your name"/></div>}
              {(entry || forgot) && <div><label htmlFor="auth-email">Email</label>
                <input id="auth-email" name="email" type="email" autoComplete="username" autoCapitalize="none" spellCheck={false}
                  defaultValue={recipient.email} placeholder="you@example.com" required maxLength={254}/></div>}
              {proof && token && <button type="button" className="auth-retry" onClick={()=>{setToken(""); setError(""); setVisible(false)}}>Using another browser? Enter the email code</button>}
              {proof && !token && <div><label htmlFor="auth-code">{reset?"Reset code":"Verification code"}</label>
                <input id="auth-code" name="code" autoComplete="one-time-code" autoCapitalize="none" spellCheck={false}
                  placeholder="Paste the code from your email" required/></div>}
              {!forgot && <div>
                <div className="auth-row"><label htmlFor="auth-password">{reset?"New password":"Password"}</label>
                  {login && <a href="/forgot-password" onClick={follow}>Forgot password?</a>}</div>
                <div className="password-field">
                  <input id="auth-password" name="password" type={visible?"text":"password"} autoComplete={signup || reset?"new-password":"current-password"}
                    autoCapitalize="none" spellCheck={false} required minLength={15} placeholder={signup || reset?"Choose a password":"Your Samvaad password"}
                    aria-describedby={signup || reset?"password-help":undefined}/>
                  <button type="button" aria-label={visible?"Hide password":"Show password"} onClick={()=>setVisible(!visible)}>
                    {visible?<EyeOff/>:<Eye/>}
                  </button>
                </div>
                {(signup || reset) && <small id="password-help">Use 15–128 characters. Spaces are welcome.</small>}
              </div>}
              <button className="auth-submit" type="submit">{busy?"Please wait…":signup && recipient.email?"Resend verification email":action}</button>
            </fieldset>
            {!enabled && <div role="status">{!account && publicStudio ? checked ? <>Could not check sign-in options. <button type="button" onClick={()=>{setChecked(false);void reload().then(()=>setChecked(true))}}>Retry</button></> : "Checking sign-in options…" :
              "Email sign-in and password recovery are unavailable."}</div>}
            {error && <p role="alert">{error}</p>}
          </form>}
        {signup && enabled && !authPaused && <p className="agreement">Google and email sign-ins stay separate. Matching verified emails share word and dubbing limits.</p>}
        {forgot && enabled && !authPaused && <p className="agreement">Use Continue with Google on the login page if you signed up with Google.</p>}
        {entry && <p className="agreement">By continuing, you agree to our {terms} and acknowledge our <a href="/privacy" onClick={follow}>Privacy Policy</a>.</p>}
      </>}
      {proof && !done && enabled && <div className="auth-switch"><a href={reset?"/forgot-password":"/create-account"} onClick={follow}>
        {reset?"Request another reset code":"Request another verification code"}
      </a></div>}
      <div className="auth-switch">{login ? <>New to Samvaad? <a href="/create-account" onClick={follow}>Create an account</a></> :
        <>{signup && !done && "Already have an account? "}<a href="/login" onClick={follow}>Log in</a></>}</div>
  </AuthShell>
}

export function AuthShell({navigate,light,onTheme,children}:ShellProps & {children:ReactNode}) {
  function follow(e:MouseEvent<HTMLAnchorElement>) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
    e.preventDefault()
    navigate(e.currentTarget.pathname)
  }
  return <div className="auth">
    <div className="mast">
      <Wordmark home={()=>navigate("/")}/>
      <div><button className="theme-toggle" aria-label={"Switch to "+(light?"dark":"light")+" mode"} onClick={onTheme}>{light?<Moon/>:<Sun/>}</button>
        <a href="/" onClick={follow}><ArrowLeft/>Back to site</a></div>
    </div>
    <div className="auth-body" role="main">
      {children}
    </div>
    <div role="contentinfo"><a href="/terms" onClick={follow}>Terms</a><span aria-hidden="true">·</span><a href="/privacy" onClick={follow}>Privacy</a></div>
  </div>
}
