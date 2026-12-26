import { leaveComposer, useLineMotion, useReveal, useWorkspaceMotion } from "./motion"
import { useProduction } from "./playback"
import { AddCharacter, Controls } from "./controls"
import { api, limit, readScript, speechRange, verifyAnalysis, voiceLabel, type Catalog, type Mode, type Project } from "./script"
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { createRoot } from "react-dom/client"
import { Check, ChevronDown, CircleAlert, FilePlus2, FileUp, Mic, Moon, PanelRightClose, Pencil, ScanText, SlidersHorizontal, Sun, Trash2, UsersRound, X } from "lucide-react"
import "@fontsource-variable/manrope/index.css"
import "@fontsource-variable/newsreader/index.css"
import "./style.css"
import { ScriptTools, type Tool } from "./ScriptTools"
import { toggleTheme } from "./landingMotion"
import { Landing } from "./Landing"
import { apiFetch, discardSession, markDirty } from "./session"
import { version } from "./version"

type Status = { remaining:number|null, sarvam:boolean }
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
  const [mode,setMode] = useState<Mode>("local")
  const [status,setStatus] = useState<Status>()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const file = useRef<HTMLInputElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const active = useRef<AbortController|null>(null)
  const [project,setProject] = useState<Project>()
  const [projects,setProjects] = useState<Pick<Project,"id"|"title">[]>([])
  const [catalog,setCatalog] = useState<Catalog>({voices:[],languages:[],sounds:[],emotions:[]})
  const [dirty,setDirty] = useState(false)
  const [focused,focus] = useState("")
  const [saving,setSaving] = useState(false)
  const [loading,setLoading] = useState(false)
  const [light,setLight] = useState(false)
  const [tool,setTool] = useState<Tool>()
  const [guide,setGuide] = useState(true)
  const [drawer,setDrawer] = useState<Side>()
  const [collapsed,setCollapsed] = useState(false)
  const [compact,setCompact] = useState(()=>window.matchMedia("(max-width: 1090px)").matches)
  const workspace = useRef<HTMLDivElement>(null)
  const production = useProduction(project,!!status?.sarvam,dirty || saving || editing,follow,refresh,status?.remaining)
  const studioRef = useLineMotion(editing ? null : project?.lines[index]?.id)
  useWorkspaceMotion(workspace,project?.id)
  const live = !!status?.sarvam
  const length = Array.from(text).length
  const line = project?.lines[index]
  const locked = busy || saving || production.submitting
  const changed = dirty || (editing && text!==project?.text)
  const theme = light ? "light" : "dark"

  useLayoutEffect(()=>{document.documentElement.dataset.theme = theme},[theme])
  useEffect(()=>{markDirty(!!text || !!project || !!projects.length)},[text,project,projects.length])
  useEffect(()=>{
    const screen = matchMedia("(max-width: 1090px)")
    const adapt = ()=>{ setCompact(screen.matches); setDrawer(undefined) }
    screen.addEventListener("change",adapt)
    void refresh()
    void list()
    return ()=>{ active.current?.abort();screen.removeEventListener("change",adapt) }
  },[])

  async function list() {
    try {
      await Promise.all([api<typeof projects>("projects").then(setProjects),api<Catalog>("catalog").then(setCatalog)])
    } catch (e) { setError((e as Error).message) }
  }

  async function refresh() {
    try {
      const response = await apiFetch("/api/status",{signal:AbortSignal.timeout(6000)})
      if (!response.ok) throw Error()
      const data:Status = await response.json()
      setStatus(data)
      if (!data.sarvam) setMode("local")
    } catch { setStatus(undefined);setMode("local") }
  }

  function present(value:Project) {
    production.stop()
    setProject(value)
    setText(value.text)
    setTitle(value.title)
    setEditing(false)
    setDirty(false)
    setIndex(Math.max(0,value.lines.findIndex(l=>l.kind==="dialogue")))
    setDrawer(undefined)
    focus("")
    setMode("local")
    setError("")
  }

  function canLeave() {
    return !(changed || (!project && text)) || window.confirm("Leave this script? Unsaved edits will be lost.")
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

  async function save() {
    if (!project || !title.trim()) return
    setSaving(true)
    setError("")
    try {
      const value = await api<Project>("projects/"+encodeURIComponent(project.id),{...project,title:title.trim()})
      setProject(value)
      setTitle(value.title)
      setDirty(false)
      void list()
    } catch (e) {setError((e as Error).message)}
    finally {setSaving(false)}
  }

  async function analyze() {
    if (locked || !text.trim() || length>limit) return
    if (project && !window.confirm("Analyze and save this script? Line assignments and take choices may change.")) return
    production.stop()
    const controller = active.current = new AbortController()
    setBusy(true)
    setError("")
    try {
      const response = await apiFetch("/api/analyze",{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({text,mode}),
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(100000)])
      })
      const result = await response.json().catch(()=>null)
      if (!response.ok || !result) throw Error(typeof result?.detail==="string" ? result.detail : "Analysis unavailable. Please retry.")
      controller.signal.throwIfAborted()
      const verified = verifyAnalysis(result,text,mode)
      const value = await api<Project>("projects",{
        id:project?.id,revision:project?.revision,title:title.trim(),text,...verified
      },controller.signal)
      controller.signal.throwIfAborted()
      if (!project) await leaveComposer(controller.signal)
      controller.signal.throwIfAborted()
      present(value)
      void list()
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof TypeError ? "Cannot reach the studio. Try again." : (e as Error).message)
    } finally {
      setBusy(false)
      active.current = null
      if (mode==="sarvam") { setMode("local");void refresh() }
    }
  }

  function replace(value:string,name:string) {
    if (!canLeave()) return false
    production.stop()
    setProject(undefined)
    setText(value)
    setTitle(name.trim().slice(0,80) || "Untitled script")
    setMode("local")
    setDirty(false)
    setEditing(false)
    setError("")
    focus("")
    return true
  }

  async function removeSession() {
    if (!window.confirm("Delete all scripts, takes and pending work in this session? This cannot be undone.")) return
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
    project,catalog,production,index,focused,
    focus:(id:string)=>{focus(id);if (id) showDirection()},
    change:(value:Project)=>{production.stop();setProject(value);setDirty(true);setError("")}
  }
  const projectsMenu = !!projects.length && (!project || projects.length>1) && <select className="projects" disabled={locked} aria-label="Open project" value={project?.id || ""} onChange={e=>void open(e.target.value)}>
    <option value="" disabled>Session scripts</option>
    {projects.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}
  </select>
  const tools = <>
    <button type="button" disabled={locked} onClick={()=>setTool("Import script")}><FileUp/>Import</button>
    <button type="button" disabled={locked} onClick={()=>setTool("Dictate")}><Mic/>Dictate</button>
    {projectsMenu}
  </>
  const saveButton = dirty && <button className="primary press" disabled={locked || !title.trim()} onClick={save}>{saving ? "Saving…" : "Save changes"}</button>
  const close = ()=>setDrawer(undefined)
  return <>
    {!project ? <Landing text={text} onText={value=>{setText(value);setError("")}}
      onSubmit={analyze} busy={busy || saving} error={error} theme={theme} onTheme={()=>setLight(!light)}
      tools={tools} onDelete={removeSession} onCancel={()=>active.current?.abort()} live={live} refresh={refresh}
      mode={mode} onMode={setMode} languages={catalog.languages} remaining={status?.remaining}/>
    : <div className="workspace" ref={workspace}>
      <header>
        <div className="brand"><img src="/mark.svg" alt=""/>Samvaad <small>{version}</small></div>
        {projectsMenu}
        <div className="actions">
          <button disabled={locked} onClick={()=>replace("","Untitled script")}><FilePlus2/>New script</button>
          <button className="theme" aria-label={light ? "Use dark theme" : "Use light theme"} onClick={e=>toggleTheme(e,()=>setLight(!light))}>{light ? <Moon/> : <Sun/>}</button>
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
            <span>Select a line, choose a voice in Direction, then generate a take. Download your mix before leaving.</span>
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
            {mode==="sarvam" && <p>This sends your script to Sarvam and uses credits. Up to 40 blocks.</p>}
            {busy && <div className="skeleton" role="status">Analyzing script…</div>}
            <div className="toolbar">
              {!editing && <span className="count" role="status">{dirty ? "Unsaved changes" : <><Check/>Saved for this session</>}</span>}
              {editing ? <button disabled={locked} onClick={()=>{setEditing(false);setText(project.text);setError("")}}>Cancel edit</button> : saveButton}
              {busy ? <button onClick={()=>active.current?.abort()}>Cancel analysis</button> : !dirty && <>
                <label className="picker"><select aria-label="Analysis mode" disabled={locked} value={mode} onChange={e=>setMode(e.target.value as Mode)}>
                  <option value="local">Local</option><option value="sarvam" disabled={!live}>Sarvam 105B{!live ? " (offline)" : ""}</option>
                </select><ChevronDown/></label>
                <button className={editing ? "primary press" : "outline"} disabled={locked || !text.trim() || length>limit || !title.trim()} onClick={analyze}><ScanText/>Analyze script</button>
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
    <input type="file" hidden accept=".txt,.md" ref={file} onChange={async e=>{
      const selected = e.target.files?.[0]
      e.target.value=""
      if (!selected) return
      try { replace(await readScript(selected),selected.name.replace(/\.[^.]+$/,"") || "Imported script") }
      catch (err) {setError((err as Error).message)}
    }}/>
    {tool && <ScriptTools tool={tool} close={()=>setTool(undefined)} refresh={refresh}
      live={live} remaining={status?.remaining} languages={catalog.languages}
      project={project} index={index} take={production.tracks[index]?.take?.id}
      local={()=>file.current?.click()} imported={replace} alternate={value=>{present(value);void list()}}/>}
  </>
}

createRoot(document.getElementById("root")!).render(<Studio/>)
