import { randomId } from "./randomId.ts"
import { timed } from "./deadline.ts"
import { Select } from "./Select"
import { Progress } from "./Progress"
import { Dub, dubExports } from "./Dub"
import { apiFetch, publicStudio } from "./session.ts"
import { useEffect, useMemo, useRef, useState } from "react"
import { api, type Job, type Line, type Character } from "./script"
import { playbackOrigin, playbackWindow, defaults, mayClip, peaks, position, restore, type Setting } from "./mix"
import { AudioLines, ChevronUp, Share2 } from "lucide-react"
import { useReveal } from "./motion"
import "./mixer.css"

type Track = {line:Line, take?:Job, actor?:Character}
type Sound = ReturnType<typeof peaks> & {buffer:AudioBuffer}
const seconds = (ms:number) => (ms / 1000).toFixed(2) + "s"
const path = (key:string) => "exports/" + key

export function Export({project,clips,disabled,initial,cache}:{cache?:Map<string,File>,initial?:"wav"|"mp3",project:string, clips:unknown[],disabled:boolean}) {
  const [format,setFormat] = useState<string>(initial ?? "wav")
  const [error,setError] = useState("")
  const [prepared,setPrepared] = useState(0)
  const [key,setKey] = useState("")
  const [result,setResult] = useState<{url:string,file:File}>()
  const share = useMemo(()=>result && typeof navigator.share==="function" && navigator.canShare?.({files:[result.file]}),[result])
  const current = useRef("")
  const poll = useRef(0)
  useEffect(()=>()=>{ if(result) URL.revokeObjectURL(result.url) },[result])
  useEffect(()=>()=>{
    clearInterval(poll.current)
    if (current.current) void api(path(current.current)+"/cancel",{}).catch(()=>{})
    current.current=""
  },[])

  const snapshot = JSON.stringify([project,clips,format])
  useEffect(()=>{
    if (!initial || disabled) return
    const file = cache?.get(snapshot)
    if (file) setResult({url:URL.createObjectURL(file),file})
    else void render()
  },[])
  async function render() {
    const id = randomId()
    current.current = id
    setKey(id)
    setPrepared(0)
    setResult(undefined)
    setError("")
    poll.current = window.setInterval(async()=>{
      try {
        const status = await api<{prepared:number}>(path(id))
        if (current.current===id) setPrepared(n=>Math.max(n,status.prepared))
      } catch { /* The render response carries the final error. */ }
    },400)
    try {
      let exportId = ""
      const blob = await timed(330000, undefined, async signal=>{
        const response = await apiFetch("/api/"+path(id),{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({project,format,clips}),signal})
        if (!response.ok) {
          const detail = (await response.json()).detail
          throw Error(typeof detail==="string" ? detail : "Export up to 500 clips.")
        }
        exportId=response.headers.get("X-Studio-Export") ?? ""
        return response.blob()
      })
      if (!blob.size || !blob.type.startsWith("audio/")) throw Error("Export unavailable. Check local services.")
      if (current.current!==id) return
      const file = new File([blob],"Samvaad."+format,{type:blob.type})
      if(exportId) dubExports.set(file,exportId)
      cache?.clear()
      cache?.set(snapshot,file)
      setResult({url:URL.createObjectURL(file),file})
    } catch (e) { setError((e as Error).message) }
    finally { clearInterval(poll.current); current.current=""; setKey("") }
  }
  return <>
    {key ? <>
      {prepared===clips.length ? <Progress label={`Encoding ${format.toUpperCase()}…`}/> :
        <Progress label="Assembling audio…" done={prepared} total={clips.length} unit="clips"/>}
      <button onClick={()=>api(path(key)+"/cancel",{}).catch(()=>setError("Unable to cancel export."))}>Cancel export</button>
    </> : <>
      <Select aria-label="Export format" value={format} options={["wav","mp3"].map(value=>({value,label:value.toUpperCase()}))}
        onChange={value=>{setFormat(value);setResult(undefined)}}/>
      {(!initial || !result) && <button className="primary press" disabled={disabled} onClick={render}>{error && !result ? "Retry export" : "Export mix"}</button>}
      {result && <>
        {initial && <><p role="status">Your story is ready</p><audio controls preload="auto" src={result.url} aria-label="Finished story"/></>}
        <a href={result.url} download={result.file.name}>Download {format.toUpperCase()}</a>
        {publicStudio && format==="wav" && !disabled && <Dub mix={result}/>}
        {share ? <button className="outline" onClick={async()=>{
          try { await navigator.share({files:[result.file]}) }
          catch (e) { if ((e as Error).name!=="AbortError") setError("Sharing unavailable. Download and attach the file instead.") }
        }}><Share2/>Share</button> : <small>Download to attach or share.</small>}
      </>}
    </>}
    {error && <span role="alert">{error}</span>}
  </>
}

export function useMixer(id:string|undefined, tracks:Track[], select:(i:number)=>void, stopSolo:()=>void, dirty:boolean) {
  const mixes = useRef(new Map<string,Setting[]>())
  const [expanded,setExpanded] = useState(false)
  const waves = useRef<HTMLDivElement>(null)
  const [settings,setSettings] = useState<Setting[]>([])
  const [sounds,setSounds] = useState(new Map<string,Sound>())
  const [error,setError] = useState("")
  const [selected,setSelected] = useState("")
  const [cursor,setCursor] = useState(0)
  const [running,setRunning] = useState(false)
  const [retry,setRetry] = useState(0)
  const player = useRef<AudioContext|null>(null)
  const timer = useRef(0)
  const lines = tracks.map(t=>t.line.id)
  const signature = JSON.stringify(lines)
  const takes = JSON.stringify(tracks.flatMap(t=>t.take ? [t.take.id] : []))
  const byLine = new Map(tracks.map((t,index)=>[t.line.id,{...t,index}]))
  function stop(at=0) {
    clearInterval(timer.current)
    if (player.current) void player.current.close()
    player.current = null
    setRunning(false)
    setCursor(at)
  }

  useEffect(()=>{
    setSelected("")
    setSettings(restore(lines,id ? mixes.current.get(id) : []))
  },[id,signature])

  useReveal(waves,expanded ? takes : null)

  useEffect(()=>{
    const controller = new AbortController()
    const ids:string[] = JSON.parse(takes)
    const cache = new Map(Array.from(sounds).filter(([key])=>ids.includes(key)))
    setSounds(cache)
    setError("")
    stop()
    async function load() {
      const decoder = new OfflineAudioContext(1,1,24000)
      let total = 0
      for (const key of ids) {
        if (controller.signal.aborted) return
        let sound = cache.get(key)
        if (!sound) {
          const response = await apiFetch("/api/jobs/"+encodeURIComponent(key)+"/audio",{signal:controller.signal})
          if (!response.ok) throw Error()
          const buffer = await decoder.decodeAudioData(await response.arrayBuffer())
          sound = {...peaks(buffer.getChannelData(0)),buffer}
          cache.set(key,sound)
        }
        total += sound.buffer.duration
        if (total>3600) throw Error("Preview is limited to one hour.")
        if (!controller.signal.aborted) setSounds(new Map(cache))
      }
    }
    if (ids.length) void load().catch(e=>{
      if (!controller.signal.aborted) setError(e.message==="Preview is limited to one hour." ? e.message : "Could not load waveform.")
    })
    return ()=>{ controller.abort(); stop() }
  },[id,takes,retry])

  const clips = position(settings.filter(s=>byLine.get(s.line)?.take),line=>
    (sounds.get(byLine.get(line)!.take!.id)?.buffer.duration ?? 0)*1000)
    .map(c=>{
      const track = byLine.get(c.line)!
      return {...c,track,sound:sounds.get(track.take!.id)}
    })
  const length = Math.max(0,...clips.map(c=>c.end))
  const complete = !!length && clips.length===tracks.length && clips.every(c=>c.sound) && !error
  const focus = clips.find(c=>c.line===selected) ?? clips[0]
  const index = settings.findIndex(s=>s.line===focus?.line)
  function save(next:Setting[]) {
    stop()
    setSettings(next)
    if (id) mixes.current.set(id,next)
  }
  function move(offset:number) {
    const next = [...settings]
    next.splice(index+offset,0,...next.splice(index,1))
    setSelected(focus.line)
    save(next)
  }

  async function start(at:number) {
    stop(at)
    stopSolo()
    document.querySelectorAll("audio").forEach(el=>el.pause())
    const context = new AudioContext()
    player.current = context
    try { await context.resume() }
    catch { if (player.current===context) { stop(); setError("Playback unavailable.") }; return }
    if (player.current!==context) return
    const origin = playbackOrigin(context.currentTime,context.baseLatency)
    for (const clip of clips) {
      if (!clip.sound || clip.end<=at) continue
      const source = context.createBufferSource()
      source.buffer = clip.sound.buffer
      const gain = context.createGain()
      const {offset,begin} = playbackWindow(origin,clip.start,at)
      const duration = source.buffer.duration
      const fade = Math.min(clip.fade/1000,duration/2)
      const volume = clip.volume/100
      gain.gain.setValueAtTime(fade ? volume*Math.min(1,offset/fade,(duration-offset)/fade) : volume,begin)
      if (fade) {
        if (offset<fade) gain.gain.linearRampToValueAtTime(volume,begin+fade-offset)
        if (offset<duration-fade) gain.gain.setValueAtTime(volume,begin+duration-fade-offset)
        gain.gain.linearRampToValueAtTime(0,begin+duration-offset)
      }
      source.connect(gain).connect(context.destination)
      source.start(begin,offset)
    }
    setRunning(true)
    let last = -1
    timer.current = window.setInterval(()=>{
      const time = at+Math.max(0,context.currentTime-origin)*1000
      if (time>=length) return stop()
      setCursor(time)
      const active = clips.filter(c=>time>=c.start && time<c.end).at(-1)
      if (active && last!==active.track.index) {
        last = active.track.index
        select(last)
        setSelected(active.line)
      }
    },60)
  }
  function seek(at:number) { if (running) start(at); else setCursor(at) }
  function slider(name:string,field:"gap"|"volume"|"fade",min:number,max:number,step:number,unit:string) {
    return <label>{name} {focus[field]}{unit}
      <input type="range" min={min} max={max} step={step} value={focus[field]} aria-label={name}
        onChange={e=>save(settings.map(s=>s.line===focus.line ? {...s,[field]:Number(e.target.value)} : s))}/>
    </label>
  }
  const panel = id && <>
    <button className="timeline-toggle" aria-expanded={!!focus && expanded} disabled={!focus}
      onClick={()=>setExpanded(!expanded)}><AudioLines/>Timeline<ChevronUp/></button>
    {focus && <div className="mix" hidden={!expanded} ref={waves}>
    <div className="mix-bar">
      <span>{seconds(cursor)} / {seconds(length)}</span>
      <Select aria-label="Mix clip" value={focus.line} onChange={line=>{
        const clip = clips.find(c=>c.line===line)
        if (!clip) return
        setSelected(clip.line)
        select(clip.track.index)
        if (complete) void start(clip.start)
      }} options={clips.map(c=>({value:c.line,label:"#"+(c.track.index+1)+" · "+c.track.actor?.name+" · "+seconds(c.start)}))}/>
      <button disabled={!index} onClick={()=>move(-1)}>Earlier</button>
      <button disabled={index===settings.length-1} onClick={()=>move(1)}>Later</button>
      {slider("Volume","volume",0,100,1,"%")}
      {slider("Gap / overlap","gap",index ? -10000 : 0,10000,50,"ms")}
      {slider("Fade in/out","fade",0,2000,10,"ms")}
      <button onClick={()=>save(lines.map(defaults))}>Reset mix</button>
    </div>
    <div className="mix-scroll">
      <div className="mix-lanes" style={{minWidth:Math.max(1,Math.min(24000,length*.045))}}>
        {Array.from(new Set(clips.map(c=>c.track.actor?.id))).map(actor=>
          <div className="mix-row" key={actor}>
            {clips.filter(c=>c.track.actor?.id===actor && c.sound).map(c=>
              <button key={c.line} aria-pressed={focus.line===c.line}
                title={"#"+(c.track.index+1)+" · "+c.track.actor?.name+" · "+seconds(c.start)}
                aria-label={"Seek to block "+(c.track.index+1)+" · "+c.track.actor?.name}
                style={{left:c.start/length*100+"%",width:(c.end-c.start)/length*100+"%",color:c.track.actor?.color}}
                onClick={e=>{
                  const box = e.currentTarget.getBoundingClientRect()
                  const ratio = e.detail ? (e.clientX-box.left)/box.width : 0
                  setSelected(c.line)
                  select(c.track.index)
                  seek(c.start+ratio*(c.end-c.start))
                }}>
                <svg preserveAspectRatio="none" viewBox={"0 0 "+c.sound!.columns+" 100"} aria-hidden>
                  <path d={c.sound!.path} stroke="currentColor" opacity={.2+.8*c.volume/100}/>
                </svg>
              </button>)}
          </div>)}
        {!!length && <i style={{left:cursor/length*100+"%"}}/>}
      </div>
    </div>
    <div className="mix-bar">
      <input type="range" aria-label="Seek story" min={0} max={Math.ceil(length)} value={cursor}
        disabled={!length} onChange={e=>seek(Number(e.target.value))}/>
      {mayClip(clips) && <span>Overlap may clip. Lower the volume of overlapping takes.</span>}
      {error ? <span role="alert">{error} <button onClick={()=>setRetry(n=>n+1)}>Retry</button></span> :
        clips.some(c=>!c.sound) && <span className="skeleton" role="status">Loading waveforms…</span>}
    </div>
    </div>}
    <div className="exports">
      <Export key={id} project={id} disabled={!complete || dirty}
        clips={clips.map(c=>({take:c.track.take!.id,start:c.start,volume:c.volume/100,fade:c.fade}))}/>
    </div>
  </>
  return {panel,error,retry:()=>setRetry(n=>n+1),exportClips:clips.map(c=>({take:c.track.take!.id,start:c.start,volume:c.volume/100,fade:c.fade})),stop,running,cursor,complete,toggle:()=>running ? stop(cursor) : start(cursor>=length ? 0 : cursor)}
}
