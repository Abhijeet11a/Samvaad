import { useLineMotion } from "./motion"
import { useProduction } from "./playback"
import { AddCharacter, Controls } from "./controls"
import { api, voiceLabel, type Catalog, type Project } from "./script"
import { useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { Moon, Sun, AudioLines, BookOpen, Check, ChevronDown, CircleAlert, FilePlus2, FileText, FileUp, LoaderCircle, ScanText, SlidersHorizontal, UsersRound } from "lucide-react"
import "@fontsource-variable/manrope/index.css"
import "@fontsource-variable/newsreader/index.css"
import "./style.css"
import { ScriptTools, type Tool } from "./ScriptTools"
import { limit, readScript, verifyAnalysis, type Analysis, type Mode } from "./script"

const sample = `The station clock strikes midnight. A train whistles in the distance.

Aanya: You came. I thought I’d missed you.

Kabir: I promised I would.

Aanya: And the last train?

Kabir: Let it go. We have the whole night.

The platform lights flicker back to life.`

type Status = { remaining:number|null, sarvam: boolean, samples: { label:string, url:string }[] }
const colors = ["#efb365", "#81cec1", "#e7a4b3", "#acb7ff", "#a9d58b"]
const label = (speaker: string | null) => speaker ?? "Review speaker"
const number = (n: number) => String(n + 1).padStart(2, "0")

function Studio() {
  const [title, setTitle] = useState("The Last Train")
  const [text, setText] = useState(sample)
  const [analysis, setAnalysis] = useState<Analysis>()
  const [editing, setEditing] = useState(true)
  const [index, setIndex] = useState(0)
  const [mode, setMode] = useState<Mode>("local")
  const [status, setStatus] = useState<Status>()
  const [refreshing, setRefreshing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const file = useRef<HTMLInputElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const active = useRef<AbortController | null>(null)
  const [project,setProject] = useState<Project>()
  const [projects,setProjects] = useState<Pick<Project,"id"|"title">[]>([])
  const [catalog,setCatalog] = useState<Catalog>({voices:[],languages:[],sounds:[],emotions:[]})
  const [dirty,setDirty] = useState(false)
  const [focused,focus] = useState("")
  const [saving,setSaving] = useState(false)
  const [light,setLight] = useState(()=>localStorage.getItem("samvaad-theme")==="light")
  useEffect(()=>{
    document.documentElement.dataset.theme = light ? "light" : "dark"
    localStorage.setItem("samvaad-theme",light ? "light" : "dark")
  },[light])
  const [tool,setTool] = useState<Tool>()
  const production = useProduction(project,!!status?.sarvam,dirty || !analysis || saving || editing,follow,refresh,status?.remaining)
  const studioRef = useLineMotion(editing ? null : project?.lines[index]?.id ?? index)
  const length = Array.from(text).length
  const blocks = (analysis && project && production.tracks.map(t=>({...t.line,speaker:t.actor?.name ?? null}))) || analysis?.blocks || []
  const line = blocks[index]
  const cast = new Map<string | null, { color:string, first:number, count:number }>()
  blocks.forEach(({speaker}, i) => {
    const entry = cast.get(speaker)
    if (entry) entry.count++
    else cast.set(speaker, { color: speaker ? colors[cast.size % colors.length] : "#ff988c", first:i, count:1 })
  })

  function change(value:Project) {
    production.stop()
    setProject(value)
    setDirty(true)
    setError("")
  }

  function present(value:Project) {
    setProject(value)
    setText(value.text)
    setTitle(value.title)
    setAnalysis({mode:value.mode,blocks:[]})
    setEditing(false)
    setDirty(false)
    setIndex(Math.max(0,value.lines.findIndex(l=>l.kind==="dialogue")))
    focus("")
    setMode("local")
  }

  async function list() {
    try {
      await Promise.all([api<typeof projects>("projects").then(setProjects),api<Catalog>("catalog").then(setCatalog)])
    } catch { setError("Unable to load projects or voices. Check local services.") }
  }

  function canLeave() {
    return !(dirty || (!project && text && text !== sample)) || window.confirm("Leave this script? Unsaved edits will be lost.")
  }

  async function open(id:string) {
    if (!id || !canLeave()) return
    active.current?.abort()
    production.stop()
    setSaving(true)
    setError("")
    try { present(await api<Project>("projects/" + encodeURIComponent(id))) }
    catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }

  async function save() {
    if (!analysis || !title.trim()) return
    setSaving(true)
    setError("")
    try {
      const value = project ? await api<Project>("projects/" + encodeURIComponent(project.id),{...project,title:title.trim()})
        : await api<Project>("projects",{title:title.trim(),text,...analysis})
      if (!project) present(value)
      else {
        setProject(value)
        setTitle(value.title)
        setDirty(false)
      }
      void list()
    } catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }

  async function refresh() {
    setRefreshing(true)
    try {
      const response = await fetch("/api/status", { signal:AbortSignal.timeout(6000) })
      if (!response.ok) throw Error()
      const data: Status = await response.json()
      setStatus({remaining:data.remaining,sarvam:data.sarvam === true, samples:data.samples.filter(s => s.url.startsWith("/api/"))})
      if (!data.sarvam) setMode("local")
    } catch {
      setStatus(undefined)
      setMode("local")
    } finally {
      setRefreshing(false)
    }
  }

  async function analyze(script: string, method: Mode) {
    if (project && !window.confirm("Analyze and save this script? Line assignments and take choices may change.")) return
    production.stop()
    active.current?.abort()
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    setError("")
    try {
      const response = await fetch("/api/analyze", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({text:script, mode:method}),
        signal:AbortSignal.any([controller.signal, AbortSignal.timeout(100000)])
      })
      const result = await response.json().catch(() => null)
      if (!response.ok || !result) {
        throw Error(typeof result?.detail === "string" ? result.detail : "Analysis unavailable. Check the local services and try again.")
      }
      if (controller.signal.aborted) return
      const verified = verifyAnalysis(result,script,method)
      if (project) {
        const updated = await api<Project>("projects",{id:project.id,revision:project.revision,title:title.trim(),text:script,...verified})
        if (!controller.signal.aborted) present(updated)
        return
      }
      setAnalysis(verified)
      setIndex(Math.max(0, verified.blocks.findIndex(b => b.kind === "dialogue")))
      setEditing(false)
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof TypeError ? "Cannot reach the studio. Check the local services and try again." : (e as Error).message)
    } finally {
      if (active.current === controller) {
        active.current = null
        setBusy(false)
      }
      if (method === "sarvam") {
        setMode("local")
        void refresh()
      }
    }
  }

  useEffect(() => {
    void refresh()
    void list()
    void analyze(sample,"local")
    return () => active.current?.abort()
  }, [])

  function edit(value:string, name?:string) {
    active.current?.abort()
    setDirty(!name)
    setBusy(false)
    setText(value)
    setAnalysis(undefined)
    setEditing(true)
    setError("")
    if (name) {
      setTitle(name)
      setMode("local")
      requestAnimationFrame(() => editor.current?.focus())
    }
  }

  function replace(value:string, name:string) {
    if (!canLeave()) return false
    production.stop()
    setProject(undefined)
    focus("")
    edit(value,name)
    return true
  }

  function jump(i:number) {
    if (!analysis) {
      editor.current?.focus()
      return
    }
    focus("")
    setIndex(i)
    setEditing(false)
    requestAnimationFrame(() => {
      const row = document.getElementById("line-" + i)
      row?.focus({preventScroll:true})
      row?.scrollIntoView({block:"nearest"})
    })
  }

  function follow(i:number) {
    focus("")
    setIndex(i)
    document.getElementById("line-" + i)?.scrollIntoView({block:"nearest"})
  }

  useEffect(() => {
    const guard = (event:BeforeUnloadEvent) => {event.preventDefault(); event.returnValue = true}
    if (dirty) window.addEventListener("beforeunload",guard)
    return () => window.removeEventListener("beforeunload",guard)
  },[dirty])

  const locked = busy || saving || production.submitting
  const controls = project && analysis && !editing && line && {project,catalog,production,index,focused,change,focus}
  const completed = analysis && !editing
  return <>
    <header>
      <div className="brand"><img src="/mark.svg" alt=""/>Samvaad</div>
      <select className="projects" disabled={locked} aria-label="Open project" value={project?.id || ""} onChange={e=>void open(e.target.value)}>
        <option value="" disabled>Open project</option>
        {projects.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}
      </select>
      <div className="actions">
        <button className="theme" aria-label={light ? "Use dark theme" : "Use light theme"} onClick={()=>setLight(!light)}>{light ? <Moon/> : <Sun/>}</button>
        <button disabled={locked} onClick={() => replace("", "Untitled script")}><FilePlus2/>New script</button>
        <button className="outline" disabled={locked} onClick={() => { production.stop(); setTool("Import script") }}><FileUp/>Import<span className="wide"> or dictate</span></button>
        <input type="file" hidden accept=".txt,.md" ref={file} onChange={async e => {
          const selected = e.target.files?.[0]
          e.target.value = ""
          if (!selected) return
          try { replace(await readScript(selected), selected.name.replace(/\.[^.]+$/, "") || "Imported script") }
          catch (err) { setError((err as Error).message) }
        }}/>
      </div>
    </header>
    <main ref={studioRef} className={project ? "saved" : ""}>
      <section className="canvas" aria-label="Script">
        <div className="heading">
          <div><span className="eyebrow">{text === sample ? "Sample script" : "Script"}</span><h1><input aria-label="Project title" value={title} maxLength={80} disabled={busy || saving} onChange={e=>{setTitle(e.target.value); setDirty(true)}}/></h1></div>
          {analysis && <div className="switch">
            <button aria-pressed={editing} disabled={locked || (!!project && dirty)} onClick={() => { production.stop(); setEditing(true); requestAnimationFrame(() => editor.current?.focus()) }}><FileText/>Edit</button>
            <button aria-pressed={!editing} onClick={() => setEditing(false)}><BookOpen/>Breakdown</button>
          </div>}
        </div>
        {editing ? <textarea disabled={busy || saving} ref={editor} aria-label="Script text" placeholder="Paste your story or write dialogue as Name: Line…" value={text} onChange={e => edit(e.target.value)} />
          : <div className="lines">{blocks.map((block,i) => {
            const name = block.speaker
            const prefix = name && block.kind === "dialogue" && block.text.trimStart().startsWith(name + ":") ? name + ":" : ""
            return <button id={"line-" + i} key={i} className="line" aria-pressed={index === i} onClick={() => {setIndex(i);focus("")}}>
              <span className="num">{number(i)}</span>
              <span><strong style={{color:production.tracks[i]?.actor?.color || cast.get(name)?.color}}>{label(name)}</strong>
              {project && <span className="badge">{production.tracks[i]?.status}</span>}
              <span className={"prose " + block.kind}>{project?.lines[i].spoken ?? block.text.trim().slice(prefix.length).trimStart()}</span>
              {block.direction && <span className="inline-direction">{block.direction}</span>}</span>
            </button>
          })}</div>}
        <footer>
          {error && <p role="alert"><CircleAlert/>{error}</p>}
          {controls && dirty && <p>Save changes before editing the script.</p>}
          {length > limit && <p role="alert">Shorten your script to 10,000 characters.</p>}
          {mode === "sarvam" && <p>This sends your script to Sarvam and uses credits. Up to 40 blocks.</p>}
          <div className="toolbar">
            {!!controls && <button className="narrow" onClick={()=>document.getElementById("inspector")?.focus()}>Direction ↓</button>}
            {analysis && <button className="outline save" disabled={locked || !title.trim() || (!!project && !dirty)} onClick={save}>
              {saving ? "Saving…" : !project ? "Save project" : dirty ? "Save changes" : "Saved"}
            </button>}
            <span className="count" role="status">{busy ? "Analyzing…" : completed ? <><Check/>{blocks.length} blocks · {analysis.mode === "local" ? "Local" : "Sarvam"}</> : length.toLocaleString() + " / 10,000"}</span>
            <label className="picker"><select aria-label="Analysis mode" disabled={busy} value={mode} onChange={e => setMode(e.target.value as Mode)}>
              <option value="local">Local</option>
              <option value="sarvam" disabled={!status?.sarvam}>Sarvam 105B{!status?.sarvam ? " (offline)" : ""}</option>
            </select><ChevronDown/></label>
            <button className="primary" disabled={locked || !text.trim() || length > limit || (!!project && (!title.trim() || (dirty && !!analysis)))} onClick={() => void analyze(text,mode)}>
              {busy ? <LoaderCircle className="spin"/> : <ScanText/>}{busy ? "Analyzing" : "Analyze script"}
            </button>
          </div>
        </footer>
      </section>
      <aside className="cast" aria-label="Characters">
        <h2><UsersRound/>Characters<span>{project?.characters.length ?? cast.size}</span></h2>
        {controls && <fieldset disabled={locked}><AddCharacter {...controls}/></fieldset>}
        {project && !editing && project.characters.map(c=>{
          const first = cast.get(c.name)?.first ?? -1
          return <button key={c.id} className="person" aria-pressed={(focused || project.lines[index]?.character) === c.id}
            onClick={()=>{ if(first>=0) jump(first); else {focus(c.id);document.getElementById("inspector")?.focus()} }}>
            <span className="avatar" style={{color:c.color}}>{Array.from(c.name)[0]}</span>
            <span>{c.name}<small>{voiceLabel(c.voice)} · {cast.get(c.name)?.count ?? 0}</small></span>
          </button>
        })}
        {!cast.size && <p>Analyze your script to identify speakers and narration.</p>}
        {!project && Array.from(cast, ([name, entry]) => <button key={JSON.stringify(name)} className="person" aria-pressed={line?.speaker === name && !editing} onClick={() => jump(entry.first)}>
          <span className="avatar" style={{color:entry.color}}>{name ? Array.from(name)[0].toUpperCase() : "?"}</span>
          <span>{label(name)}<small>{entry.count} {entry.count === 1 ? "block" : "blocks"}</small></span>
        </button>)}
        {text !== sample && <button className="outline example" disabled={locked} onClick={() => replace(sample,"The Last Train")}><BookOpen/>Load sample</button>}
      </aside>
      <aside className="direction" aria-label="Direction" id="inspector" tabIndex={-1}>
        <div className="inspector-nav">
          <button className="narrow" onClick={()=>jump(index)}>↑ Back to script</button>
          {controls && dirty && <button className="narrow outline" disabled={locked || !title.trim()} onClick={save}>Save changes</button>}
        </div>
        <h2><SlidersHorizontal/>Direction</h2>
        {controls && !focused && <div className="script-actions">
          <button className="outline" disabled={locked || dirty} onClick={()=>{ production.stop(); setTool("Translate") }}>Translate</button>
          {line.kind === "dialogue" && <button className="outline" disabled={locked || dirty} onClick={()=>{ production.stop(); setTool("Review direction") }}>Review direction</button>}
          {production.tracks[index]?.take && <button className="outline" disabled={locked || dirty} onClick={()=>{ production.stop(); setTool("Verify take") }}>Verify take</button>}
        </div>}
        {controls ? <fieldset disabled={saving || busy}><Controls {...controls}/></fieldset> : line && !editing ? <>
          <p>Save this project to cast voices and generate takes.</p>
          <div className="detail">
            <span className="eyebrow">Block {number(index)} · {line.kind}</span>
            <h3 style={{color:cast.get(line.speaker)?.color}}>{label(line.speaker)}</h3>
            <div className="quote">{line.text.trim()}</div>
          </div>
          <h4>Delivery note</h4>
          <p>{!line.speaker ? "Add a speaker name before this line in the editor, then analyze again." : line.direction || (analysis?.mode === "local" ? "Local analysis identifies speakers. Use Sarvam 105B for delivery suggestions." : "No direction suggested for this block.")}</p>
        </> : <p>Select a block after analysis to review its speaker and delivery.</p>}
        <div className="samples">
          <h2><AudioLines/>Voice samples</h2>
          {status?.samples.length ? <>
            <p>Synthetic speech from a separate test line.</p>
            {status.samples.map(s => <div key={s.url}><h4>{s.label}</h4><audio onPlay={event=>{production.stop();document.querySelectorAll("audio").forEach(a=>{if(a!==event.currentTarget)a.pause()})}} aria-label={s.label} controls preload="none" src={s.url}/></div>)}
          </> : <p role="status">{refreshing ? "Checking for local samples…" : status ? "No local samples yet." : "Could not reach the local studio."}</p>}
          <button className="outline" disabled={refreshing || busy} onClick={() => { void refresh(); void list() }}>Refresh samples</button>
        </div>
      </aside>
    </main>
    {!editing && production.transport}
    {tool && <ScriptTools tool={tool} close={()=>setTool(undefined)} refresh={refresh}
      live={!!status?.sarvam} remaining={status?.remaining} languages={catalog.languages}
      project={project} index={index} take={production.tracks[index]?.take?.id}
      local={()=>file.current?.click()} imported={replace} alternate={value=>{present(value); void list()}}/>}
  </>
}

createRoot(document.getElementById("root")!).render(<Studio/>)
