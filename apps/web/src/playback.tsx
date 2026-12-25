import { useMixer } from "./mixer"
import { useEffect, useRef, useState } from "react"
import { Pause, Play, Square } from "lucide-react"
import { activeJob, api, cancelJob, preferred, submitJob, type Job, type Project } from "./script"

export function useProduction(project:Project|undefined, live:boolean, dirty:boolean, select:(i:number)=>void, refresh:()=>void, remaining?:number|null) {
  const id = project?.id
  const [jobs,setJobs] = useState<Job[]>([])
  const [submitting,setSubmitting] = useState(false)
  const [error,setError] = useState("")
  const [loaded,setLoaded] = useState(false)
  const [tick,setTick] = useState(0)
  const audio = useRef<HTMLAudioElement|null>(null)
  const [playing,setPlaying] = useState<{id:string,story:boolean,paused:boolean,duration:number}>()
  const batch = useRef(false)
  const cancelPending = useRef(false)

  function stopSolo() {
    audio.current?.pause()
    audio.current = null
    setPlaying(undefined)
  }

  useEffect(() => {
    setJobs([])
    setLoaded(false)
    setError("")
    stop()
    return () => { audio.current?.pause(); batch.current = false }
  },[id])

  useEffect(() => {
    if (!id) return
    let disposed = false
    let timer:number
    async function poll() {
      try {
        const next = await api<Job[]>("jobs?project=" + encodeURIComponent(id!))
        if (disposed) return
        setJobs(next)
        setLoaded(true)
        if (next.some(activeJob)) timer = window.setTimeout(poll,1200)
        else refresh()
      } catch {
        if (!disposed) {
          setLoaded(false)
          setError("Cannot check takes. Refresh before generating more.")
        }
      }
    }
    void poll()
    return () => { disposed = true; clearTimeout(timer) }
  },[id,tick])

  const actors = new Map(project?.characters.map(c => [c.id,c]))
  const histories = new Map<string, Job[]>()
  for (const job of jobs) {
    const history = histories.get(job.line)
    if (history) history.push(job)
    else histories.set(job.line,[job])
  }
  const tracks = (project?.lines ?? []).map(line => {
    const actor = actors.get(line.character ?? "")
    const history = histories.get(line.id) ?? []
    const pending = history.find(activeJob)
    const take = preferred(line,actor,history)
    const status = pending ? pending.state + " " + pending.progress + "%" :
      take ? "Ready" : !actor ? "Assign speaker" : history[0]?.state === "done" ? "Settings changed" : history[0]?.state
    return {line,actor,take,pending,history,status}
  })
  const allowance = remaining === 0 ? "Local request limit reached. Check credits, raise SAMVAAD_LIVE_REQUESTS in .env and restart." :
    live ? `Synthetic speech · ${remaining} local requests left` : "Live generation off. Check local configuration."
  const blocked = !loaded || submitting || dirty || !live
  const missing = tracks.filter(t => t.actor && !t.take && !t.pending)
  const ready = tracks.filter(t => t.take)
  const running = jobs.filter(activeJob)
  const mixer = useMixer(id,tracks,select,stopSolo,dirty)
  function stop() { stopSolo(); mixer.stop() }

  async function submit(lines:string[],force=false) {
    if (blocked || batch.current || !project) return
    if (lines.length > 1 && !window.confirm("Generate " + lines.length + " blocks? Each may use Sarvam credits.")) return
    batch.current = true
    cancelPending.current = false
    setSubmitting(true)
    setError("")
    try {
      for (const line of lines) {
        if (!batch.current) break
        const job = await submitJob(project,line,force,()=>cancelPending.current)
        setJobs(current => [job,...current.filter(j=>j.id!==job.id)])
      }
    } catch (e) { setError((e as Error).message) }
    finally {
      batch.current = false
      setSubmitting(false)
      setTick(n => n + 1)
    }
  }

  async function cancel(entries:Job[],all=false) {
    if (all) {
      batch.current = false
      cancelPending.current = true
    }
    setError("")
    try {
      for (const job of entries) {
        try { await cancelJob(job) }
        catch (e) { setError((e as Error).message) }
      }
    } finally { setTick(n => n + 1) }
  }

  function play(take:Job) {
    const player = audio.current ?? new Audio()
    function failure() {
      if (audio.current !== player) return
      stop()
      setError("Unable to play this take. Check the local audio file.")
    }
    if (playing && playing.id === take.id) {
      if (playing.paused) void player.play().catch(failure)
      else player.pause()
      setPlaying({...playing,paused:!playing.paused})
      return
    }
    stop()
    document.querySelectorAll("audio").forEach(a => a.pause())
    audio.current = player
    setPlaying({id:take.id,story:false,paused:false,duration:0})
    player.onloadedmetadata = () => setPlaying(prev => prev?.id === take.id ? {...prev,duration:player.duration} : prev)
    player.onended = () => { if (audio.current === player) stop() }
    player.onerror = failure
    player.src = "/api/jobs/" + encodeURIComponent(take.id) + "/audio"
    void player.play().catch(e => { if (e.name !== "AbortError") failure() })
  }

  const transport = project && <div className="transport" aria-label="Story preview">
    {mixer.panel}
    <button className="outline" disabled={!mixer.complete}
      onClick={mixer.toggle}>
      {mixer.running ? <><Pause/>Pause</> : <><Play/>{mixer.cursor ? "Resume" : "Play story"}</>}
    </button>
    {(playing || mixer.running || !!mixer.cursor) && <button aria-label="Stop playback" onClick={stop}><Square/></button>}
    <div className="readiness" role="status">
      <b>{ready.length + " / " + tracks.length + " ready"}</b>
      <small>{dirty ? "Save before generating" : live ? "Synthetic speech · Uses credits" : "Live generation unavailable"}</small>
    </div>
    {(!!running.length || submitting) && <button onClick={() => cancel(running,true)}>Cancel all{!submitting && " (" + running.length + ")"}</button>}
    {submitting ? <button onClick={() => {batch.current=false}}>Stop queueing</button> :
      <button className="outline" disabled={blocked || !missing.length} onClick={() => submit(missing.map(t=>t.line.id))}>Generate missing ({missing.length})</button>}
    {error && <div role="alert">{error} <button onClick={() => { setTick(t=>t+1); setError("") }}>Refresh</button></div>}
  </div>

  return {allowance,tracks,playing,play,stop,jobs,blocked,submit,cancel,transport,submitting}
}
export type Production = ReturnType<typeof useProduction>
