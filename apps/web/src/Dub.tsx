import { useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { DubClip, type Segment } from "./DubClip"
import { Select } from "./Select"
import { Languages, X, ArrowRightLeft, Minus, Plus, Download, Check, AudioLines } from "lucide-react"
import { timed } from "./deadline"
import { apiFetch } from "./session"
import { languages } from "./dubLanguages"
import "./dub.css"

type State = "pending" | "exporting" | "completed" | "failed"
type Summary = {unlimited?:boolean,remaining:number,limit:number,maxSeconds:number,job?:string,state?:State,progress?:number,target?:string}
type Mix = {file:File,url:string}
export const dubExports = new WeakMap<File,string>()
const base = "/api/dubs"
const choices = Object.entries(languages).map(([code,label])=>({value:code+"-IN",label}))
const languageName=(code?:string)=>choices.find(item=>item.value===code)?.label

async function request(path:string, parent:AbortSignal, options:RequestInit={}, audio=false) {
  return timed(90000,parent,async signal=>{
    const res=await apiFetch(base+path,{...options,signal})
    if(!res.ok) {
      const error=await res.json().catch(()=>null)
      throw Error(typeof error?.detail==="string" ? error.detail : "Dubbing is unavailable right now.")
    }
    if(!audio) return res.json()
    const file=await res.blob()
    if(!file.size || !file.type.startsWith("audio/")) throw Error("The audio download was incomplete.")
    return file
  })
}

export function Dub({mix}:{mix:Mix}) {
  const [open,setOpen]=useState(false)
  return <>
    <button type="button" className="outline" aria-haspopup="dialog" onClick={()=>setOpen(true)}><Languages/>Dub WAV</button>
    {open && createPortal(<DubDialog mix={mix} close={()=>setOpen(false)}/>,document.body)}
  </>
}

function DubDialog({mix,close}:{mix:Mix,close:()=>void}) {
  const modal=useRef<HTMLDialogElement>(null)
  const [source,setSource]=useState("en-IN")
  const [target,setTarget]=useState("hi-IN")
  const [speakers,setSpeakers]=useState("2")
  const [clip,setClip]=useState<Segment|null>(null)
  const [consent,agree]=useState(false)
  const [summary,update]=useState<Summary>()
  const [busy,setBusy]=useState("")
  const [error,report]=useState("")
  const [check,refresh]=useState(0)
  const [paused,pause]=useState(false)
  const active=useRef<AbortController|null>(null)

  useEffect(()=>{
    const node=modal.current!
    node.showModal()
    return ()=>{node.close();active.current?.abort()}
  },[])

  useEffect(()=>{
    const c=new AbortController()
    report("")
    pause(false)
    request("",c.signal).then(value=>{
      if(!c.signal.aborted) update(value)
    }).catch(e=>{if(!c.signal.aborted) report(e.message)})
    return ()=>c.abort()
  },[check])

  const job=summary?.job
  const [again,setAgain]=useState(false)
  const pending=summary?.state==="pending" || summary?.state==="exporting"
  useEffect(()=>{
    if(!job || !pending || paused) return
    const c=new AbortController()
    let count=0
    let timer=window.setTimeout(poll,8000)
    async function poll() {
      try {
        const {state,progress}=await request("/"+encodeURIComponent(job!),c.signal)
        if(c.signal.aborted) return
        update(prev=>prev && {...prev,state,progress})
        if(state==="completed" || state==="failed") return
        if(++count<90) timer=window.setTimeout(poll,8000)
        else pause(true)
      } catch(e) {
        if(!c.signal.aborted){pause(true);report((e as Error).message)}
      }
    }
    return ()=>{c.abort();clearTimeout(timer)}
  },[job,pending,paused])

  const available = summary && (summary.unlimited || summary.remaining>0)

  async function act(format?:"wav"|"mp3") {
    if(active.current || !summary) return
    const controller=active.current=new AbortController()
    const signal=controller.signal
    report("")
    setBusy(format || "submit")
    try {
      if(format && job) {
        const blob=await request("/"+encodeURIComponent(job)+"/"+format,signal,{},true)
        const link=document.createElement("a")
        link.href=URL.createObjectURL(blob)
        link.download="Samvaad-dub."+format
        document.body.append(link)
        link.click()
        link.remove()
        window.setTimeout(()=>URL.revokeObjectURL(link.href),60000)
      } else if(!format && clip && consent && !pending && available) {
        agree(false)
        const query=new URLSearchParams({source,target,speakers,consent:"synthetic-only",
          export:dubExports.get(mix.file) ?? "",start:String(clip.start),end:String(clip.end)})
        const data=await request("?"+query,signal,{method:"POST",body:""})
        if(!data?.job) throw Error("No job confirmation.")
        setAgain(false)
        update({...summary,remaining:summary.unlimited ? 0 : summary.remaining-1,job:data.job,state:"pending",target,progress:undefined})
      }
    } catch(e) {
      if(!signal.aborted) {
        report((e as Error).message)
        if(!format) update(undefined)
      }
    } finally {
      active.current=null
      if(!signal.aborted) setBusy("")
    }
  }

  const working=pending || busy==="submit"
  const done=summary?.state==="completed" && !again && !working
  const exporting=summary?.state==="exporting"
  const amount=working && !exporting && Number.isFinite(summary?.progress) ? summary?.progress : undefined
  const title=done?"Dub ready":working?(exporting?"Exporting":"Dubbing in progress"):"Dub your WAV"
  const targetLabel=languageName(busy==="submit"?target:summary?.target)
  const limit=summary?.maxSeconds ?? 30
  const change=(from:string,to:string)=>{
    setSource(from);setTarget(to);agree(false)
  }
  return <dialog ref={modal} className="dub-dialog" aria-labelledby="dub-title" onCancel={close}>
    <div className="dub-head">
      <div className="dub-mark" aria-hidden>{done?<Check/>:<AudioLines/>}</div>
      <button type="button" aria-label="Close" onClick={close}><X/></button>
    </div>
    <h2 id="dub-title" aria-live="polite">{title}</h2>
    {summary && <div className="dub-meta">
      <strong>{summary.unlimited ? "Unlimited dubs" : summary.remaining+" of "+summary.limit+" free dubs left"}</strong>
      <span>{working || done ? targetLabel : "Up to "+limit+"s"}</span>
    </div>}
    {working && <>
      <div className="dub-wave" aria-hidden>{Array.from({length:47},(_,i)=>
        <i key={i} style={{height:(9+Math.abs(Math.sin(i*.63)*Math.cos(i*.22))*44)+"px",animationDelay:(-i*.09)+"s"}}/>)}</div>
      <div className="dub-meter">
        <progress aria-label={title} max={100} value={amount}/>
        {amount!==undefined && <strong>{amount}%</strong>}
      </div>
      <p role="status">{paused?"Status checks paused.":"You can close this dialog and check back in this tab."}</p>
    </>}
    {done && <>
      <div className="dub-downloads">{(["wav","mp3"] as const).map(format=>
        <button key={format} type="button" disabled={!!busy} className={format==="wav"?"primary":"outline"} onClick={()=>act(format)}>
          <Download/>{busy===format?"Preparing…":"Download "+format.toUpperCase()}</button>)}</div>
      {available && <button className="dub-link" onClick={()=>{setAgain(true);report("");agree(false)}}>Dub another language</button>}
    </>}
    {summary && !working && !done && <>
      {summary.state==="failed" && <p role="alert">The last dub failed. Check your allowance before trying again.</p>}
      {!available ? <p>More dubs on the first of next month (IST).</p> :
        !dubExports.has(mix.file) ? <p role="alert">Export this WAV again to dub it.</p> :
        <>
          <DubClip file={mix.file} onChange={next=>{setClip(next);agree(false)}}/>
          <div className="dub-langs">
            <div><span>From</span><Select aria-label="Source language" value={source} options={choices}
              onChange={v=>change(v,v===target?source:target)}/></div>
            <button className="dub-swap" aria-label="Swap languages" onClick={()=>change(target,source)}><ArrowRightLeft/></button>
            <div><span>To</span><Select aria-label="Target language" value={target} options={choices}
              onChange={v=>change(v===source?target:source,v)}/></div>
          </div>
          <div className="dub-count">
            <span>Speakers</span>
            <button aria-label="Fewer speakers" disabled={speakers==="1"} onClick={()=>{setSpeakers(String(+speakers-1));agree(false)}}><Minus/></button>
            <output aria-label="Speakers">{speakers}</output>
            <button aria-label="More speakers" disabled={speakers==="9"} onClick={()=>{setSpeakers(String(+speakers+1));agree(false)}}><Plus/></button>
          </div>
          <label className="dub-consent"><input type="checkbox" checked={consent} onChange={e=>agree(e.target.checked)}/>
            I have rights to these synthetic voices and consent to Sarvam cloning them for this dub.</label>
          <button className="primary dub-start" disabled={!consent || !clip || !!busy} onClick={()=>act()}><Languages/>Upload &amp; dub</button>
          <p>{summary.unlimited ? "Shared generation limits still apply." : "One dub per accepted job · Resets on the 1st (IST)."}</p>
        </>}
      {again && <button className="dub-link" onClick={()=>setAgain(false)}>Back to downloads</button>}
    </>}
    {error && <p role="alert">{error}</p>}
    {!summary && !error && <p role="status">Checking your allowance…</p>}
    {((!summary && error) || paused) && <button className="outline dub-start" onClick={()=>{update(undefined);refresh(n=>n+1)}}>Check status</button>}
  </dialog>
}
