import { useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { AudioLines, BookOpen, Check, ChevronDown, CircleAlert, FilePlus2, FileText, FileUp, LoaderCircle, ScanText, SlidersHorizontal, UsersRound } from "lucide-react"
import "@fontsource-variable/manrope/index.css"
import "@fontsource-variable/newsreader/index.css"
import "./style.css"
import { limit, readScript, verifyAnalysis, type Analysis, type Mode } from "./script"

const sample = `The station clock strikes midnight. A train whistles in the distance.

Aanya: You came. I thought I’d missed you.

Kabir: I promised I would.

Aanya: And the last train?

Kabir: Let it go. We have the whole night.

The platform lights flicker back to life.`

type Status = { sarvam: boolean, samples: { label:string, url:string }[] }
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
  const length = Array.from(text).length
  const blocks = analysis?.blocks ?? []
  const line = blocks[index]
  const cast = new Map<string | null, { color:string, first:number, count:number }>()
  blocks.forEach(({speaker}, i) => {
    const entry = cast.get(speaker)
    if (entry) entry.count++
    else cast.set(speaker, { color: speaker ? colors[cast.size % colors.length] : "#ff988c", first:i, count:1 })
  })

  async function refresh() {
    setRefreshing(true)
    try {
      const response = await fetch("/api/status", { signal:AbortSignal.timeout(6000) })
      if (!response.ok) throw Error()
      const data: Status = await response.json()
      setStatus({sarvam:data.sarvam === true, samples:data.samples.filter(s => s.url.startsWith("/api/"))})
      if (!data.sarvam) setMode("local")
    } catch {
      setStatus(undefined)
      setMode("local")
    } finally {
      setRefreshing(false)
    }
  }

  async function analyze(script: string, method: Mode) {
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
    void analyze(sample,"local")
    return () => active.current?.abort()
  }, [])

  function edit(value:string, name?:string) {
    active.current?.abort()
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
    if (text && text !== sample && !window.confirm("Replace your current script? Unsaved edits will be lost.")) return
    edit(value,name)
  }

  function jump(i:number) {
    setIndex(i)
    setEditing(false)
    requestAnimationFrame(() => {
      const row = document.getElementById("line-" + i)
      row?.focus({preventScroll:true})
      row?.scrollIntoView({block:"nearest"})
    })
  }

  const completed = analysis && !editing
  return <>
    <header>
      <div className="brand"><img src="/mark.svg" alt=""/>Samvaad</div>
      <span className="tagline">Every character deserves a voice.</span>
      <div className="actions">
        <button onClick={() => replace("", "Untitled script")}><FilePlus2/>New script</button>
        <button className="outline" onClick={() => file.current?.click()}><FileUp/>Import<span className="wide"> TXT / MD</span></button>
        <input type="file" hidden accept=".txt,.md" ref={file} onChange={async e => {
          const selected = e.target.files?.[0]
          e.target.value = ""
          if (!selected) return
          try { replace(await readScript(selected), selected.name.replace(/\.[^.]+$/, "") || "Imported script") }
          catch (err) { setError((err as Error).message) }
        }}/>
      </div>
    </header>
    <main>
      <section className="canvas" aria-label="Script">
        <div className="heading">
          <div><span className="eyebrow">{text === sample ? "Sample script" : "Script"}</span><h1>{title}</h1></div>
          {analysis && <div className="switch">
            <button aria-pressed={editing} onClick={() => { setEditing(true); requestAnimationFrame(() => editor.current?.focus()) }}><FileText/>Edit</button>
            <button aria-pressed={!editing} onClick={() => setEditing(false)}><BookOpen/>Breakdown</button>
          </div>}
        </div>
        {editing ? <textarea ref={editor} aria-label="Script text" placeholder="Paste your story or write dialogue as Name: Line…" value={text} onChange={e => edit(e.target.value)} />
          : <div className="lines">{blocks.map((block,i) => {
            const name = block.speaker
            const prefix = name && block.kind === "dialogue" && block.text.trimStart().startsWith(name + ":") ? name + ":" : ""
            return <button id={"line-" + i} key={i} className="line" aria-pressed={index === i} onClick={() => setIndex(i)}>
              <span className="num">{number(i)}</span>
              <span><strong style={{color:cast.get(name)?.color}}>{label(name)}</strong>
              <span className={"prose " + block.kind}>{block.text.trim().slice(prefix.length).trimStart()}</span>
              {block.direction && <span className="inline-direction">{block.direction}</span>}</span>
            </button>
          })}</div>}
        <footer>
          {error && <p role="alert"><CircleAlert/>{error}</p>}
          {length > limit && <p role="alert">Shorten your script to 10,000 characters.</p>}
          {mode === "sarvam" && <p>This sends your script to Sarvam and uses credits. Up to 40 blocks.</p>}
          <div className="toolbar">
            <span className="count" role="status">{busy ? "Analyzing…" : completed ? <><Check/>{blocks.length} blocks · {analysis.mode === "local" ? "Local" : "Sarvam"}</> : length.toLocaleString() + " / 10,000"}</span>
            <label className="picker"><select aria-label="Analysis mode" disabled={busy} value={mode} onChange={e => setMode(e.target.value as Mode)}>
              <option value="local">Local</option>
              <option value="sarvam" disabled={!status?.sarvam}>Sarvam 105B{!status?.sarvam ? " (offline)" : ""}</option>
            </select><ChevronDown/></label>
            <button className="primary" disabled={busy || !text.trim() || length > limit} onClick={() => void analyze(text,mode)}>
              {busy ? <LoaderCircle className="spin"/> : <ScanText/>}{busy ? "Analyzing" : "Analyze script"}
            </button>
          </div>
        </footer>
      </section>
      <aside className="cast" aria-label="Characters">
        <h2><UsersRound/>Characters<span>{cast.size}</span></h2>
        {!cast.size && <p>Analyze your script to identify speakers and narration.</p>}
        {Array.from(cast, ([name, entry]) => <button key={JSON.stringify(name)} className="person" aria-pressed={line?.speaker === name && !editing} onClick={() => jump(entry.first)}>
          <span className="avatar" style={{color:entry.color}}>{name ? Array.from(name)[0].toUpperCase() : "?"}</span>
          <span>{label(name)}<small>{entry.count} {entry.count === 1 ? "block" : "blocks"}</small></span>
        </button>)}
        {text !== sample && <button className="outline example" onClick={() => replace(sample,"The Last Train")}><BookOpen/>Load sample</button>}
      </aside>
      <aside className="direction" aria-label="Direction">
        <h2><SlidersHorizontal/>Direction</h2>
        {line && !editing ? <>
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
            {status.samples.map(s => <div key={s.url}><h4>{s.label}</h4><audio aria-label={s.label} controls preload="none" src={s.url}/></div>)}
          </> : <p role="status">{refreshing ? "Checking for local samples…" : status ? "No local samples yet." : "Could not reach the local studio."}</p>}
          <button className="outline" disabled={refreshing || busy} onClick={() => void refresh()}>Refresh samples</button>
        </div>
      </aside>
    </main>
  </>
}

createRoot(document.getElementById("root")!).render(<Studio/>)
