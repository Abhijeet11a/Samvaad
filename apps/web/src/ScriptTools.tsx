import { timed, checkAbort } from "./deadline.ts"
import { apiFetch } from "./session.ts"
import { useEffect, useRef, useState } from "react"
import { useReveal } from "./motion"
import { Select } from "./Select"
import { CloudUpload, FileText, X } from "lucide-react"
import { limit, readScript, type Project } from "./script"
import "./tools.css"

export type Tool = "Import script" | "Dictate" | "Translate" | "Review direction" | "Verify take"
type Props = {
  tool:Tool, close:()=>void, refresh:()=>void, live:boolean,
  languages:string[], project?:Project, index:number, take?:string,
  imported:(text:string,name:string)=>boolean, alternate:(project:Project)=>void
}
type Translation = { id:string, text:string, language:string }
type Check = {
  transcript:string, missing:string[], unexpected:string[], review:boolean, confidence:number|null,
  timestamps:{word:string,start:number,end:number}[]
}
type Review = Record<"speaker"|"emotion"|"intent",number>
const maxBytes = 4_000_000
const names = new Intl.DisplayNames(["en"], {type:"language"})
const percent = (n:number) => Math.round(n*100) + "%"

async function post<T>(path:string,data:object,signal:AbortSignal):Promise<T> {
  const binary = data instanceof Blob
  return timed(path==="dictate"?310000:180000, signal, async signal=>{
    const response = await apiFetch("/api/" + path, {
      method:"POST", signal,
      headers:{"Content-Type":binary ? data.type.split(";")[0] : "application/json"},
      body:binary ? data : JSON.stringify(data)
    })
    const result = await response.json().catch(()=>null)
    checkAbort(signal)
    if (!response.ok || !result) throw Error(typeof result?.detail === "string" ? result.detail : "Studio unavailable. Try again.")
    return result
  })
}

function VoiceNote({ready,recording}:{ready:(note?:Blob)=>void,recording:(active:boolean)=>void}) {
  const [state,setState] = useState<"idle"|"asking"|"recording"|"paused">("idle")
  const [error,setError] = useState("")
  const [url,setUrl] = useState("")
  const recorder = useRef<MediaRecorder | null>(null)
  const disposed = useRef(false)
  const timer = useRef<number>(0)
  const [seconds,setSeconds] = useState(0)
  useEffect(()=>{
    disposed.current = false
    return ()=>{
      disposed.current = true
      clearInterval(timer.current)
      recorder.current?.stream.getTracks().forEach(track=>track.stop())
    }
  },[])
  useEffect(()=>()=>URL.revokeObjectURL(url),[url])

  async function start() {
    let stream:MediaStream | undefined
    setError("")
    setState("asking")
    recording(true)
    try {
      const mimeType = ["audio/webm","audio/mp4"].find(type=>MediaRecorder.isTypeSupported(type))
      if (!mimeType) throw Error()
      stream = await navigator.mediaDevices.getUserMedia({audio:true})
      if (disposed.current) {
        stream.getTracks().forEach(track=>track.stop())
        return
      }
      const current = recorder.current = new MediaRecorder(stream,{mimeType,audioBitsPerSecond:64000})
      const chunks:Blob[] = []
      current.ondataavailable = e=>chunks.push(e.data)
      current.onerror = ()=>setError("Recording failed. Check your microphone.")
      current.onstop = ()=>{
        clearInterval(timer.current)
        current.stream.getTracks().forEach(track=>track.stop())
        if (disposed.current) return
        recording(false)
        setState("idle")
        const note = new Blob(chunks,{type:mimeType})
        if (!note.size || note.size > maxBytes) return setError("Record a shorter, non-empty note under 4 MB.")
        setUrl(URL.createObjectURL(note))
        ready(note)
      }
      current.start()
      setUrl("")
      ready()
      setState("recording")
      setSeconds(0)
      const started = performance.now()
      timer.current = window.setInterval(()=>{
        const elapsed = Math.floor((performance.now()-started)/1000)
        setSeconds(elapsed)
        if (elapsed>=179 && current.state!=="inactive") current.stop()
      },250)
    } catch {
      stream?.getTracks().forEach(track=>track.stop())
      recording(false)
      setState("idle")
      setError("Microphone unavailable. Allow access in a browser supporting WebM or MP4 recording.")
    }
  }

  return <>
    <p>Record locally for up to 3 minutes including pauses. Listen before sending to Sarvam Dictate (up to 7 requests).</p>
    {state==="recording" || state==="paused" ? <>
      <span role="timer">{seconds}s / 180s </span>
      <button className="outline" onClick={()=>{
        const mic = recorder.current
        if (mic?.state==="recording") { mic.pause(); setState("paused") }
        else if (mic?.state==="paused") { mic.resume(); setState("recording") }
      }}>{state==="paused"?"Resume":"Pause"}</button>
      <button className="primary press" onClick={()=>recorder.current?.stop()}>Stop recording</button>
    </>
      : <button className="outline" disabled={state==="asking"} onClick={start}>{state==="asking" ? "Waiting for microphone…" : "Start recording"}</button>}
    {url && <audio controls aria-label="Voice note preview" src={url}/>}
    {error && <p role="alert">{error}</p>}
  </>
}

function Verification({result}:{result:Check}) {
  return <>
    <h3>{result.review ? "Listen and review" : "Transcript matches"}</h3>
    <p>{result.transcript}</p>
    {!!result.missing.length && <p>Missing from transcript · {result.missing.join(", ")}</p>}
    {!!result.unexpected.length && <p>Unexpected words · {result.unexpected.join(", ")}</p>}
    {result.confidence != null && <p>Language detection confidence · {percent(result.confidence)}</p>}
    {!!result.timestamps?.length && <details><summary>Word times</summary>
      {result.timestamps.map((t,i)=><p key={i}>{t.start.toFixed(2)}–{t.end.toFixed(2)} s · {t.word}</p>)}
    </details>}
    <p>Recognition can miss words. Differences don’t prove mispronunciation. Your take is unchanged. Try another reading to compare.</p>
  </>
}

export function ScriptTools({tool,close,refresh,live,languages,project,index,take,imported,alternate}:Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  useReveal(dialog,tool)
  const request = useRef<AbortController | null>(null)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState("")
  const picker = useRef<HTMLInputElement>(null)
  const [file,setFile] = useState<File>()
  const [dragging,setDragging] = useState(false)
  const pdf = file && /\.pdf$/i.test(file.name)
  function select(files:FileList|null) {
    if (!files?.length || busy) return
    const selected = files[0]
    setFile(undefined)
    setError("")
    if (files.length!==1 || !/\.(pdf|txt|md)$/i.test(selected.name) || !selected.size)
      return setError("Choose one non-empty TXT, MD or PDF file.")
    if (selected.size>maxBytes || (/\.pdf$/i.test(selected.name) && selected.type && selected.type!=="application/pdf"))
      return setError("Choose a valid file up to 4 MB.")
    setFile(selected)
  }
  const [note,setNote] = useState<Blob>()
  const [recording,setRecording] = useState(false)
  const [preview,setPreview] = useState<string>()
  const [review,setReview] = useState<Review>()
  const [check,setCheck] = useState<Check>()
  const [whole,setWhole] = useState(false)
  const [draft,setDraft] = useState<Translation[]>()
  const line = project?.lines[index]
  const source = project?.lines.filter(l=>whole || l.id===line?.id).map(l=>({
    id:l.id,text:l.spoken,language:l.language || project.characters.find(c=>c.id===l.character)?.language || ""
  })) ?? []
  const [target,setTarget] = useState(languages.find(code=>code!==source[0]?.language) || "")
  const changed = source.filter(l=>l.language!==target)
  const count = tool==="Translate" ? changed.length : 1
  const disabled = !live
  const length = Array.from(preview ?? "").length
  useEffect(()=>{
    const modal = dialog.current!
    modal.showModal()
    return ()=>{ request.current?.abort(); modal.close() }
  },[])

  async function run(action:(signal:AbortSignal)=>Promise<void>) {
    const controller = request.current = new AbortController()
    setBusy(true)
    setError("")
    try { await action(controller.signal) }
    catch (e) { if (!controller.signal.aborted) setError((e as Error).message) }
    finally { if (request.current===controller) setBusy(false); refresh() }
  }
  function extract(path:string,blob:Blob) {
    void run(async signal=>{
      const {text} = await post<{text:string}>(path,blob,signal)
      if (!text?.trim()) throw Error("No text detected. Try a clearer source.")
      setPreview(text)
    })
  }
  return <dialog ref={dialog} className="script-tools" aria-labelledby="tool-heading" onCancel={e=>{e.preventDefault();close()}}>
    <div className="tool-title"><h2 id="tool-heading">{tool}</h2><button aria-label="Close" onClick={close}><X/></button></div>
    {tool!=="Import script" && !draft && preview===undefined && !check && !review &&
      <p>{!live ? "AI processing is unavailable. Try again later." :
        "Continuing sends the selected content to Sarvam for AI processing."}</p>}
    <fieldset disabled={busy}>
      {(tool==="Import script" || tool==="Dictate") && (preview===undefined ? <>
        {tool==="Import script" ? <>
        <input ref={picker} hidden type="file" accept=".txt,.md,.pdf" onChange={e=>{
          select(e.target.files)
          e.target.value=""
        }}/>
        <button className="upload-zone" type="button" data-drag={dragging}
          onClick={()=>picker.current?.click()} onDragOver={e=>{e.preventDefault();setDragging(true)}}
          onDragLeave={e=>{if (!e.currentTarget.contains(e.relatedTarget as Node|null)) setDragging(false)}}
          onDrop={e=>{e.preventDefault();setDragging(false);select(e.dataTransfer.files)}}>
          <CloudUpload aria-hidden/><b>{dragging?"Drop to select":"Drop a script here"}</b>
          <small>TXT, Markdown or PDF · Up to 4 MB</small>
          <span>{file?"Choose another file":"Browse files"}</span>
        </button>
        {file && <div className="selected-file" role="status"><FileText/>
          <div><b>{file.name}</b><small>{file.name.split(".").pop()?.toUpperCase()} · {(file.size/1024).toLocaleString(undefined,{maximumFractionDigits:2})} KB</small></div>
          <button aria-label="Remove file" onClick={()=>{setFile(undefined);setError("")}}><X/></button>
        </div>}
        <p>TXT and MD stay on this device. Extracting text sends the PDF, including scanned pages, to Sarvam Document AI.</p>
        {pdf && disabled && <p role="status">PDF extraction unavailable. Try again later or open a text file.</p>}
        {file && !busy && <button className="primary press" disabled={pdf && disabled} onClick={()=>{
          if (pdf) extract("document",file.slice(0,file.size,"application/pdf"))
          else void run(async signal=>{
            const text = await readScript(file)
            checkAbort(signal)
            setPreview(text)
          })
        }}>{error?"Try again":pdf?"Extract PDF text":"Preview text"}</button>}
        </> : <>
        <VoiceNote ready={setNote} recording={setRecording}/>
        {note && <button className="primary press" disabled={disabled || recording} onClick={()=>extract("dictate",note)}>Transcribe voice note</button>}
        </>}
      </> : <>
        <label>Edit extracted script<textarea rows={9} value={preview} onChange={e=>setPreview(e.target.value)}/></label>
        <p>{length.toLocaleString()} / 10,000 characters</p>
        <button className="primary press" disabled={!preview.trim() || length>limit} onClick={()=>{ if (imported(preview,file?.name.replace(/\.[^.]+$/,"").slice(0,80) || "Imported script")) close() }}>Use this script</button>
        {file && <button onClick={()=>setPreview(undefined)}>Back to file</button>}
      </>)}
      {project && line && <>
        {tool!=="Import script" && !whole && <p className="quote">{line.spoken}</p>}
        {tool==="Verify take" && (check ? <Verification result={check}/> :
          <button className="primary press" disabled={disabled || !take} onClick={()=>run(async signal=>setCheck(await post<Check>("verify",{project:project.id,take},signal)))}>Transcribe selected take with Saaras</button>)}
        {tool==="Review direction" && !review && <p>Includes neighboring lines, speaker, emotion and delivery note for context.</p>}
        {tool==="Review direction" && (review ? <>
          <p>Likelihood each choice needs review. Your direction is unchanged.</p>
          {Object.entries(review).map(([key,value])=><p key={key}>{key} · {percent(value)} {value>=0.5 && <strong> · Review manually</strong>}</p>)}
        </> : <button className="primary press" disabled={disabled} onClick={()=>run(async signal=>setReview(await post<Review>("review",{project:project.id,line:line.id},signal)))}>Check direction with Prism</button>)}
        {tool==="Translate" && (draft ? <>
          <p>Edit the translated lines. Saving creates a separate project with the original cast.</p>
          {draft.map((item,i)=>{
            const original = project.lines.find(l=>l.id===item.id)!
            return <label key={item.id}>{project.characters.find(c=>c.id===original.character)?.name || "Unassigned"} · {original.spoken}
              <textarea rows={3} lang={item.language} value={item.text} onChange={e=>setDraft(draft.map((l,j)=>i===j ? {...l,text:e.target.value} : l))}/>
            </label>
          })}
          <button className="primary press" disabled={!draft.length || draft.some(l=>!l.text.trim())} onClick={()=>run(async signal=>{
            const value = await post<Project>("alternate",{project:project.id,revision:project.revision,lines:draft},signal)
            alternate(value)
            close()
          })}>Save alternate project</button>
        </> : <>
          <label>Scope<Select aria-label="Scope" value={whole?"story":"line"} onChange={v=>setWhole(v==="story")}
            options={[{value:"line",label:"Selected line"},{value:"story",label:"Whole story"}]}/></label>
          <label>Translate into<Select aria-label="Translate into" value={target} onChange={setTarget}
            options={languages.map(value=>({value,label:value==="od-IN"?"Odia":names.of(value)||value}))}/></label>
          <p>Review a translated copy before saving. Your original stays intact.</p>
          {source.some(l=>!l.language) && <p>Assign a source language to each line first.</p>}
          {source.some(l=>Array.from(l.text).length>2000) && <p>Shorten each line to 2,000 characters first.</p>}
          <button className="primary press" disabled={disabled || !count || !target || source.some(l=>!l.language || Array.from(l.text).length>2000)} onClick={()=>run(async signal=>{
            const result = await post<{lines:Translation[]}>("translate",{lines:source,target},signal)
            setDraft(result.lines)
          })}>Preview translation</button>
        </>)}
      </>}
    </fieldset>
    {busy && <div role="status"><div className="skeleton"/>
      <p>{tool==="Dictate"?"Transcribing in order…":pdf?"Uploading and extracting PDF text…":file?"Reading text…":"Working…"} You can cancel here. Processing already started may finish.</p>
      <button className="outline" onClick={()=>{request.current?.abort();setBusy(false)}}>Cancel request</button></div>}
    {error && <p role="alert">{error}</p>}
  </dialog>
}
