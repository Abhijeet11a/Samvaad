import { timed, checkAbort } from "./deadline.ts"
import { Select } from "./Select"
import { AuthPage, AuthShell, authRoute } from "./AuthPage"
import { InfoPage } from "./InfoPage"
import { Export } from "./mixer"
import { Progress } from "./Progress"
import { leaveComposer, useLineMotion, useReveal, useWorkspaceMotion } from "./motion"
import { useProduction } from "./playback"
import { AddCharacter, Controls } from "./controls"
import { api, limit, speechRange, verifyAnalysis, voiceLabel, type Catalog, type Mode, type Project } from "./script"
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { createRoot } from "react-dom/client"
import { Check, CircleAlert, FilePlus2, FileUp, Mic, Moon, PanelRightClose, Pencil, ScanText, SlidersHorizontal, Sun, Trash2, UsersRound, X } from "lucide-react"
import "@fontsource-variable/manrope/index.css"
import "@fontsource-variable/newsreader/index.css"
import "./style.css"
import { ScriptTools, type Tool } from "./ScriptTools"
import { toggleTheme, usePointerWave } from "./landingMotion"
import { Landing } from "./Landing"
import { apiFetch, ensureSession, discardSession, markDirty, publicStudio, authPaused, readAccount } from "./session"
import { AccountPage, useAccount } from "./Account"

const lockedPreview = !!import.meta.env.VITE_HOSTED_LOCKED && !publicStudio
type Status = { sarvam:boolean }
class CapacityError extends Error {}
type Side = "cast" | "direction"
const number = (n:number) => String(n+1).padStart(2,"0")

function Panel({name,compact,visible,close,children}:{
  name:Side, compact:boolean, visible:boolean, close:()=>void, children:ReactNode
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const label = name==="cast" ? "Characters" : "Direction"
  useLayoutEffect(()=>{
    const node = dialog.current
    if (!node || !visible) return
    node.showModal()
    return ()=>node.close()
  },[compact,visible])
  useReveal(dialog,visible ? name : null)
  if (!visible) return null
  return compact ?
    <dialog ref={dialog} className={"drawer "+name} aria-label={label} onCancel={e=>{ e.preventDefault();close() }}>
      {children}
    </dialog> : <aside className={name} aria-label={label}>{children}</aside>
}

function Studio() {
  const [title,setTitle] = useState("Untitled script")
  const [text,setText] = useState("")
  const [editing,setEditing] = useState(false)
  const [index,setIndex] = useState(0)
  const [create,setCreate] = useState(false)
  const [format,setFormat] = useState<"wav"|"mp3">("mp3")
  const [path,setPath] = useState(()=>["/sample","/result","/studio"].includes(location.pathname) ? "/" : location.pathname)
  const member = useAccount(navigate,path)
  const [notice,setNotice] = useState("")
  const [phase,setPhase] = useState("")
  const rendered = useRef(new Map<string,File>())
  const sample = useRef({before:"",after:""})
  function navigate(next:string) {
    production.stop()
    if (busy && next!=="/result" && next!=="/studio") active.current?.abort()
    if (path==="/result" && next!=="/studio" && production.working) void production.cancelAll()
    setTool(undefined)
    setDrawer(undefined)
    if(location.pathname!==next) history.pushState(null,"",next)
    setPath(next)
    window.scrollTo(0,0)
  }
  async function home() {
    if (saving || loading) return
    if (dirty) {
      if (!title.trim()) { setError("Enter a project title before leaving."); return }
      if (!window.confirm("Save your changes and return to the composer?") || !await save()) return
    }
    if (editing && text!==project?.text && !window.confirm("Continue editing this script in the composer?")) return
    if (production.working && !window.confirm("Cancel the remaining recordings and return to the composer?")) return
    if (path==="/studio" && production.working) await production.cancelAll()
    setEditing(false)
    setCreate(false)
    navigate("/")
    void refresh()
  }
  const [status,setStatus] = useState<Status>()
  const [availability,setAvailability] = useState("checking")
  const statusCheck = useRef(0)
  const catalogStarted = useRef(false)
  const studioRoute = ["/","/sample","/studio","/result"].includes(path)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const editor = useRef<HTMLTextAreaElement>(null)
  const active = useRef<AbortController|null>(null)
  const [project,setProject] = useState<Project>()
  const [projects,setProjects] = useState<Pick<Project,"id"|"title">[]>([])
  const [catalog,setCatalog] = useState<Catalog>({voices:[],languages:[],sounds:[],emotions:[]})
  const [dirty,setDirty] = useState(false)
  const [focused,focus] = useState("")
  const [saving,setSaving] = useState(false)
  const [loading,setLoading] = useState(false)
  usePointerWave()
  const [light,setLight] = useState(false)
  const [tool,setTool] = useState<Tool>()
  const [guide,setGuide] = useState(true)
  const [drawer,setDrawer] = useState<Side>()
  const [collapsed,setCollapsed] = useState(false)
  const [compact,setCompact] = useState(()=>window.matchMedia("(max-width: 1090px)").matches)
  const workspace = useRef<HTMLDivElement>(null)
  const production = useProduction(project,!!status?.sarvam,dirty || saving || editing,follow,refresh,dirty && !saving && !editing && title.trim() ? ()=>save() : undefined)
  const studioRef = useLineMotion(editing ? null : project?.lines[index]?.id)
  useWorkspaceMotion(workspace,project?.id)
  const live = !!status?.sarvam
  const length = Array.from(text).length
  const line = project?.lines[index]
  const locked = busy || saving || production.submitting
  const changed = dirty || (editing && text!==project?.text)
  const theme = light ? "light" : "dark"

  useEffect(()=>{
    if (!project && ["/sample","/studio","/result"].includes(location.pathname) && path==="/") history.replaceState(null,"","/")
    function back() {
      if ((changed || busy) && !window.confirm("Leave this view? Unsaved changes may be lost.")) {
        history.pushState(null,"",path)
        return
      }
      active.current?.abort()
      if (changed && path==="/studio" && project) {
        setEditing(false)
        setDirty(false)
        setText(project.text)
        void api<Project>("projects/"+encodeURIComponent(project.id)).then(restored=>{
          setProject(restored)
          setTitle(restored.title)
        }).catch(()=>setError("Could not restore saved changes."))
      }
      if (path==="/studio" && production.working) void production.cancelAll()
      const next = location.pathname
      if (path==="/sample" && next==="/") { sample.current.after=text;setText(sample.current.before) }
      if (path==="/" && next==="/sample") { sample.current.before=text;setText(sample.current.after) }
      navigate(next)
    }
    window.addEventListener("popstate",back)
    return ()=>window.removeEventListener("popstate",back)
  })
  useLayoutEffect(()=>{document.documentElement.dataset.theme = theme},[theme])
  useEffect(()=>{markDirty(!!text || !!project || !!projects.length)},[text,project,projects.length])
  useEffect(()=>{
    const screen = matchMedia("(max-width: 1090px)")
    const adapt = ()=>{ setCompact(screen.matches); setDrawer(undefined) }
    screen.addEventListener("change",adapt)
    return ()=>{ active.current?.abort();screen.removeEventListener("change",adapt) }
  },[])

  useEffect(()=>{
    if (studioRoute) void refresh()
    else void member.reload()
  },[studioRoute])

  async function list() {
    if (lockedPreview) return
    try {
      await Promise.all([api<typeof projects>("projects").then(setProjects),api<Catalog>("catalog").then(setCatalog)])
    } catch (e) { setError((e as Error).message) }
  }

  async function refresh() {
    if (lockedPreview) return
    const check = ++statusCheck.current
    setAvailability("checking")
    void member.reload()
    try {
      await ensureSession()
      if (check!==statusCheck.current) return
      if (!catalogStarted.current) {
        catalogStarted.current = true
        void list()
      }
      const data = await timed(10000, undefined, async signal=>{
        const response = await apiFetch("/api/status",{signal})
        if (!response.ok) throw Error()
        const result = await response.json()
        if (typeof result?.sarvam!=="boolean") throw Error()
        return result as Status
      })
      if (check!==statusCheck.current) return
      setStatus(data)
      setAvailability(data.sarvam ? "" : "Audio generation is temporarily unavailable. You can still edit your script.")
    } catch (e) {
      if (check!==statusCheck.current) return
      setStatus(undefined)
      setAvailability(e instanceof Error && /^(Studio session limit reached|Session expired|Session closed)/.test(e.message)
        ? e.message : "Couldn’t check audio availability. Your script is unchanged.")
    }
  }

  function present(value:Project,route="/studio") {
    production.stop()
    setProject(value)
    navigate(route)
    setText(value.text)
    setTitle(value.title)
    setEditing(false)
    setDirty(false)
    setIndex(Math.max(0,value.lines.findIndex(l=>l.kind==="dialogue")))
    setDrawer(undefined)
    focus("")
    setError("")
  }

  function canLeave() {
    return !(changed || (path!=="/studio" && text && text!==project?.text)) || window.confirm("Leave this script? Unsaved edits will be lost.")
  }

  async function open(id:string) {
    if (!id || !canLeave()) return
    production.stop()
    setLoading(true)
    setSaving(true)
    try { present(await api<Project>("projects/"+encodeURIComponent(id))) }
    catch (e) {setError((e as Error).message)}
    finally {setSaving(false);setLoading(false)}
  }

  async function save(valueToSave=project) {
    if (!valueToSave || !title.trim()) return false
    setSaving(true)
    setError("")
    try {
      const value = await api<Project>("projects/"+encodeURIComponent(valueToSave.id),{...valueToSave,title:title.trim()})
      setProject(value)
      setTitle(value.title)
      setDirty(false)
      void list()
      return true
    } catch (e) {setError((e as Error).message);return false}
    finally {setSaving(false)}
  }

  async function analyze(generate=false) {
    if (locked || !text.trim() || length>limit) return
    const previous = path==="/studio" ? project : undefined
    if (previous && !window.confirm("Analyze and save this script? Line assignments and take choices may change.")) return
    production.stop()
    const controller = active.current = new AbortController()
    setBusy(true)
    setError("")
    try {
      setNotice("")
      setPhase("Analyzing your script…")
      async function direct(mode:Mode) {
        return timed(mode==="sarvam" ? 320000 : 15000, controller.signal, async signal=>{
          const response = await apiFetch("/api/analyze",{
            method:"POST",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({text,mode}),
            signal
          })
          const result = await response.json().catch(()=>null)
          if (!response.ok || !result) {
            const message = typeof result?.detail==="string" ? result.detail : "Analysis unavailable. Please retry."
            if (response.status===409 || (publicStudio && [401,402,403,429,503].includes(response.status))) throw new CapacityError(message)
            throw Error(message)
          }
          return verifyAnalysis(result,text,mode)
        })
      }
      const verified = generate && live ? await direct("sarvam").catch(reason=>{
        checkAbort(controller.signal)
        if (reason instanceof CapacityError) throw reason
        const why = reason instanceof Error && !(reason instanceof TypeError) ? reason.message : "AI direction unavailable."
        setNotice(why+" Using local script cues.")
        return direct("local")
      }) : await direct("local")
      if ("language_fallback" in verified) setNotice("Language assistance unavailable. Using local pronunciation cues.")
      setPhase("Casting voices…")
      const value = await api<Project>("projects",{
        automatic:true,id:previous?.id,revision:previous?.revision,title:title.trim(),text,...verified
      },controller.signal)
      checkAbort(controller.signal)
      if (!previous) await leaveComposer(controller.signal)
      checkAbort(controller.signal)
      present(value,generate ? "/result" : "/studio")
      if (generate) production.prepare("result")
      void list()
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof TypeError ? "Cannot reach the studio. Try again." : (e as Error).message)
    } finally {
      setBusy(false)
      active.current = null
      void refresh()
    }
  }

  function replace(value:string,name:string) {
    if (!canLeave()) return false
    production.stop()
    navigate("/")
    setProject(undefined)
    setText(value)
    setTitle(name.trim().slice(0,80) || "Untitled script")
    setDirty(false)
    setEditing(false)
    setError("")
    focus("")
    return true
  }

  async function removeSession() {
    if (!window.confirm("Delete all scripts, takes and pending work in this session? This cannot be undone.")) return
    if (lockedPreview) { markDirty(false); window.location.replace("/"); return }
    active.current?.abort()
    production.stop()
    setSaving(true)
    try { await discardSession(); window.location.reload() }
    catch (e) {setError((e as Error).message);setSaving(false)}
  }

  function follow(i:number) {
    focus("")
    setIndex(i)
    document.getElementById("line-"+i)?.scrollIntoView({block:"nearest"})
  }

  function editLine() {
    if (!project) return
    production.stop()
    setEditing(true)
    requestAnimationFrame(()=>{
      editor.current?.focus()
      const [start,end] = speechRange(project.lines,index)
      editor.current?.setSelectionRange(start,end)
    })
  }

  function hideDirection() {
    if (compact) setDrawer(undefined)
    else {
      setCollapsed(true)
      requestAnimationFrame(()=>document.getElementById("show-direction")?.focus())
    }
  }

  function showDirection() {
    if (compact) setDrawer("direction")
    else {
      setCollapsed(false)
      if (collapsed) requestAnimationFrame(()=>document.getElementById("close-direction")?.focus())
    }
  }

  const controls = project && line && !editing && {
    project,catalog,production,index,focused,confirm:(value:Project)=>void save(value),
    focus:(id:string)=>{focus(id);if (id) showDirection()},
    change:(value:Project)=>{production.stop();setProject(value);setDirty(true);setError("")}
  }
  const projectsMenu = !!projects.length && (path!=="/studio" || projects.length>1) && <Select disabled={locked} aria-label="Open project"
    value={path==="/studio" ? project?.id || "" : ""} onChange={id=>{if(id) void open(id)}}
    options={[{value:"",label:"Session scripts"},...projects.map(item=>({value:item.id,label:item.title}))]}/>
  const tools = lockedPreview ? null : <>
    <button type="button" disabled={locked} onClick={()=>setTool("Import script")}><FileUp/>Import</button>
    <button type="button" disabled={locked} onClick={()=>setTool("Dictate")}><Mic/>Dictate</button>
    {projectsMenu}
  </>
  const saveButton = dirty && <button className="primary press" disabled={locked || !title.trim()} onClick={()=>save()}>{saving ? "Saving…" : "Save changes"}</button>
  const close = ()=>setDrawer(undefined)
  const guidePage = !studioRoute
  const auth = authRoute(path)
  return <>
    {member.modal}
    {path==="/account" ? <AuthShell navigate={navigate} light={light} onTheme={()=>setLight(value=>!value)}>
      <AccountPage account={member.account} reload={member.reload} checked={member.checked} reason={member.reason}/>
    </AuthShell> : auth ? <AuthPage key={path} reason={member.reason} route={auth} navigate={navigate} account={member.account} reload={member.reload}
      light={light} onTheme={()=>setLight(value=>!value)}/> : guidePage && <InfoPage path={path} navigate={next=>next==="/" ? void home() : navigate(next)} onDelete={removeSession}/>}
    {project && path==="/result" ? <main className="result-page"><section className="result-card">
      <small><a className="home-link" href="/" onClick={e=>{e.preventDefault();void home()}}>Samvaad</a> · {project.lines.length} lines</small>
      <h1>Your story</h1>
      {notice && <p role="status">{notice}</p>}
      {!production.mixer.complete && <>
        {production.progress}
        {production.working ? !production.assembling && <button onClick={production.cancelAll}>Cancel</button> :
          production.mixer.error ? <button onClick={production.mixer.retry}>Retry loading audio</button> :
          <button onClick={()=>{void refresh();production.prepare("result")}}>Retry unfinished lines</button>}
        {(production.mixer.error || production.error) && <p role="alert">{production.mixer.error || production.error}</p>}
      </>}
      {production.mixer.complete && <Export cache={rendered.current} initial={format} disabled={false} project={project.id} clips={production.mixer.exportClips}/>}
      <button className="outline" onClick={()=>navigate("/studio")}>Edit in studio</button>
      {member.button}
      <button onClick={()=>void home()}>Back to composer</button>
    </section></main>
    : !project || path!=="/studio" ? <div hidden={guidePage} style={guidePage?{display:"none"}:{display:"contents"}}><Landing create={create} setCreate={setCreate} home={home} text={text} onText={value=>{setText(value);setError("")}}
      lockedPreview={lockedPreview} availability={availability} account={member.account} accountButton={member.button} feedback={member.feedback}
      phase={phase} onSubmit={()=>analyze(true)} onEdit={()=>analyze()} busy={busy || saving} error={error} theme={theme} onTheme={()=>setLight(value=>!value)}
      tools={tools} onDelete={removeSession} onCancel={()=>active.current?.abort()} live={live} refresh={refresh}
      format={format} onFormat={setFormat} navigate={navigate}
      onSample={value=>{if(path!=="/sample") sample.current={before:text,after:value};setText(value);navigate("/sample");void refresh()}}
      languages={catalog.languages}/></div>
    : <div className="workspace" ref={workspace}>
      <header>
        <a className="brand home-link" href="/" onClick={e=>{e.preventDefault();void home()}}><img src="/mark.svg" alt=""/>Samvaad</a>
        {projectsMenu}
        <div className="actions">
          {member.button}
          <button disabled={locked} onClick={()=>replace("","Untitled script")}><FilePlus2/>New script</button>
          <button className="theme" aria-label={light ? "Use dark theme" : "Use light theme"} onClick={()=>toggleTheme(()=>setLight(value=>!value))}>{light ? <Moon/> : <Sun/>}</button>
          <button aria-label="Delete session" title="Delete session" onClick={removeSession} disabled={saving}><Trash2/></button>
        </div>
      </header>
      <main ref={studioRef} className={collapsed ? "collapsed" : ""}>
        <section className="canvas" aria-label="Script">
          <div className="heading">
              <div><span className="eyebrow">Script · {project.lines.length} {project.lines.length===1?"line":"lines"}</span>
              <h1><input autoComplete="off" aria-label="Project title" value={title} maxLength={80} disabled={locked || editing} onChange={e=>{setTitle(e.target.value);setDirty(true)}}/></h1></div>
            {!editing && <div className="script-nav">
              {compact && <button className="outline" onClick={()=>setDrawer("cast")}><UsersRound/>Cast</button>}
              <button disabled={locked || dirty} className="outline" onClick={editLine}><Pencil/>Edit line</button>
              {(compact || collapsed) && <button id="show-direction" className="outline" onClick={showDirection}><SlidersHorizontal/>Direction</button>}
            </div>}
          </div>
          {guide && !editing && <div className="guide">
            <span>Play story prepares missing lines with Sarvam. Select a line to adjust its delivery. Download before leaving.</span>
            <button aria-label="Dismiss guide" onClick={()=>setGuide(false)}><X/></button>
          </div>}
          {loading || busy ? <div className="loading-lines" aria-label="Loading script" role="status">
            {[1,2,3].map(n=><div className="skeleton" key={n}/>)}
          </div> : editing ? <textarea autoComplete="off" ref={editor} disabled={locked} aria-label="Script text" value={text} onChange={e=>{
              const value = e.target.value
              setText(project.text.includes("\r\n") ? value.replaceAll("\n","\r\n") : value)
            }}/>
          : <div className="lines">{production.tracks.map(({line:entry,actor,status},i)=>
            <button id={"line-"+i} key={entry.id} className="line" aria-pressed={index===i} onClick={()=>{setIndex(i);focus("")}}>
              <span className="num">{number(i)}</span>
              <span><strong style={{color:actor?.color}}>{actor?.name ?? "Review speaker"}</strong>
                <span className="badge">{status}</span>
                <span className={"prose "+entry.kind}>{entry.spoken}</span>
                {entry.direction && <span className="inline-direction">{entry.direction}</span>}</span>
            </button>)}</div>}
          <footer>
            {error && <p role="alert"><CircleAlert/>{error}<button onClick={()=>{setError("");void refresh();void list()}}>Refresh</button></p>}
            {length>limit && <p role="alert">Shorten your script to 10,000 characters.</p>}
            {busy && <Progress label={phase}/>}
            <div className="toolbar">
              {!editing && <span className="count" role="status">{dirty ? "Unsaved changes" : <><Check/>Saved for this session</>}</span>}
              {editing ? <button disabled={locked} onClick={()=>{setEditing(false);setText(project.text);setError("")}}>Cancel edit</button> : saveButton}
              {busy ? <button onClick={()=>active.current?.abort()}>Cancel analysis</button> : editing && !dirty && <>
                <button className={editing ? "primary press" : "outline"} disabled={locked || !text.trim() || length>limit || !title.trim()} onClick={()=>analyze()}><ScanText/>Analyze script</button>
              </>}
            </div>
          </footer>
        </section>
        <Panel name="cast" compact={compact} visible={!compact || drawer==="cast"} close={close}>
          <h2><UsersRound/>Characters<span>{project.characters.length}</span>{compact && <button aria-label="Close cast" onClick={close}><X/></button>}</h2>
          {controls && <fieldset disabled={locked}><AddCharacter {...controls}/></fieldset>}
          {loading ? <div className="skeleton" role="status">Loading cast…</div> : project.characters.map(c=>{
            const assigned = project.lines.filter(l=>l.character===c.id)
            return <button key={c.id} className="person" disabled={editing} aria-pressed={(focused || line?.character)===c.id}
              onClick={()=>{
                if (assigned.length) follow(project.lines.indexOf(assigned[0]))
                else focus(c.id)
                showDirection()
              }}>
              <span className="avatar" style={{color:c.color}}>{Array.from(c.name)[0]}</span>
              <span>{c.name}<small>{voiceLabel(c.voice)} · {assigned.length}</small></span>
            </button>
          })}
          {!project.characters.length && <p>Add a character and assign them to a line.</p>}
        </Panel>
        <Panel name="direction" compact={compact} visible={compact ? drawer==="direction" : !collapsed} close={close}>
          <h2><SlidersHorizontal/>Direction<button id="close-direction" aria-label="Close direction" onClick={hideDirection}>{compact ? <X/> : <PanelRightClose/>}</button></h2>
          {compact && saveButton}
          {compact && error && <p role="alert">{error}</p>}
          {controls && !focused && <div className="script-actions">
            <button className="outline" disabled={locked || dirty} onClick={()=>{production.stop();setTool("Translate")}}>Translate</button>
            {line.kind==="dialogue" && <button className="outline" disabled={locked || dirty} onClick={()=>{production.stop();setTool("Review direction")}}>Review direction</button>}
            {production.tracks[index]?.take && <button className="outline" disabled={locked || dirty} onClick={()=>{production.stop();setTool("Verify take")}}>Verify take</button>}
          </div>}
          {loading || busy ? <div className="skeleton" role="status">Loading direction…</div> : controls ? <fieldset disabled={saving || busy}><Controls {...controls}/></fieldset> : <p>Analyze your changes to direct each line.</p>}
        </Panel>
      </main>
      {production.transport}
    </div>}
    {tool && <ScriptTools tool={tool} close={()=>setTool(undefined)} refresh={refresh}
      live={live} languages={catalog.languages}
      project={project} index={index} take={production.tracks[index]?.take?.id}
      imported={replace} alternate={value=>{present(value);void list()}}/>}
  </>
}

function AccountReturn() {
  const [status,setStatus] = useState(authPaused ? "Google sign-in is paused" : "Checking your account…")
  useEffect(()=>{
    if (authPaused) return
    let active = true
    function check() {
      setStatus("Checking your account…")
      void readAccount().then(account=>{
        if (!active) return
        if (account.signedIn) {
          // Notify other tabs without sharing account details or session credentials.
          try { localStorage.setItem("samvaad-signed-in", String(Date.now())) } catch { /* Focus and polling remain available. */ }
        }
        setStatus(account.signedIn ? "Signed in" : "You’re signed out")
      }).catch(()=>{ if (active) setStatus("Could not confirm sign-in") })
    }
    check()
    window.addEventListener("focus",check)
    return ()=>{ active = false; window.removeEventListener("focus",check) }
  },[])
  return <main className="result-page"><section className="result-card">
    <h1 role="status">{status}</h1>
    <p>If you already have a Samvaad tab open, return to it to continue with your script.</p>
    <a className="home-link" href="/">Open a new studio</a>
  </section></main>
}

createRoot(document.getElementById("root")!).render(
  publicStudio && location.pathname==="/signed-in" ? <AccountReturn/> : <Studio/>)
