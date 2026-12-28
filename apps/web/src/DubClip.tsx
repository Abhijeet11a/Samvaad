import { useEffect, useRef, useState } from "react"
import { Play, Square } from "lucide-react"

export type Segment = {start:number,end:number}
type Sound = {rate:number, samples:Int16Array, peaks:number[]}

// The studio renderer produces mono 16-bit PCM. Preserve source frame offsets,
// including for WAVs containing metadata before the data chunk.
async function read(file:File):Promise<Sound> {
  const buffer=await file.arrayBuffer()
  const view=new DataView(buffer)
  let rate=0
  for(let pos=12;pos+8<=buffer.byteLength;){
    const tag=view.getUint32(pos)
    const size=view.getUint32(pos+4,true)
    pos+=8
    if(tag===0x666d7420 && size>=16 && view.getUint16(pos,true)===1 &&
       view.getUint16(pos+2,true)===1 && view.getUint16(pos+14,true)===16) rate=view.getUint32(pos+4,true)
    if(tag===0x64617461 && rate && size%2===0){
      const samples=new Int16Array(buffer,pos,size/2)
      const peaks=Array.from({length:100},(_,i)=>{
        let peak=0
        for(let n=Math.floor(i*samples.length/100);n<(i+1)*samples.length/100;n++)
          peak=Math.max(peak,Math.abs(samples[n]))
        return Math.max(4,Math.sqrt(peak/32768)*100)
      })
      return {samples,rate,peaks}
    }
    pos+=size+(size%2)
  }
  throw Error()
}

export function DubClip({file,onChange}:{file:File,onChange:(value:Segment|null)=>void}){
  const [sound,setSound]=useState<Sound>()
  const [selection,setSelection]=useState<Segment>({start:0,end:0})
  const [playing,setPlaying]=useState(false)
  const [error,setError]=useState("")
  const player=useRef<AudioContext|null>(null)
  function stop(){
    const context=player.current
    player.current=null
    if(context) void context.close()
    setPlaying(false)
  }
  useEffect(()=>{
    let active=true
    onChange(null)
    read(file).then(data=>{
      if(!active) return
      if(data.samples.length<data.rate){setError("Choose at least one second of audio.");return}
      const initial={start:0,end:Math.min(data.samples.length,30*data.rate)}
      setSound(data);setSelection(initial);onChange(initial)
    }).catch(()=>{if(active)setError("Export this WAV again to select audio.")})
    return ()=>{active=false;stop()}
  },[file])
  if(!sound) return <p role="status">{error || "Reading your WAV…"}</p>
  const {samples,rate,peaks}=sound
  const total=samples.length, max=30*rate
  if(total<=max)return null
  const {start,end}=selection
  const seconds=(n:number)=>(n/rate).toFixed(2)+"s"
  function select(next:Segment){
    stop();setError("");setSelection(next);onChange(next)
  }
  async function preview(){
    if(player.current){stop();return}
    try {
      const ctx=player.current=new AudioContext()
      const source=ctx.createBufferSource()
      const audio=ctx.createBuffer(1,end-start,rate)
      const output=audio.getChannelData(0)
      for(let i=0;i<output.length;i++)output[i]=samples[start+i]/32768
      source.buffer=audio;source.connect(ctx.destination)
      source.onended=()=>{if(player.current===ctx)stop()}
      setPlaying(true);await ctx.resume()
      if(player.current===ctx)source.start()
    } catch {stop();setError("Preview unavailable. Check audio playback.")}
  }
  return <div className="dub-clip">
    <div><strong>Choose a clip</strong><button type="button" onClick={preview}>{playing?<Square/>:<Play/>}{playing?"Stop":"Preview"}</button></div>
    <div className="dub-track" aria-hidden>
      {peaks.map((peak,i)=><i key={i} style={{height:peak+"%"}}/>)}
      <b style={{left:start/total*100+"%",width:(end-start)/total*100+"%"}}/>
    </div>
    <label>Start<input type="range" min={0} max={total-rate} step={1} value={start} aria-label="Clip start" aria-valuetext={seconds(start)}
      onChange={e=>{const n=+e.target.value;select({start:n,end:Math.min(n+max,Math.max(end,n+rate))})}}
      onKeyDown={e=>{if(e.key==="ArrowRight" || e.key==="ArrowLeft"){e.preventDefault();const n=Math.max(0,Math.min(total-rate,start+(e.key==="ArrowRight"?1:-1)*rate/10));select({start:n,end:Math.min(n+max,Math.max(end,n+rate))})}}}/><span>{seconds(start)}</span></label>
    <label>End<input type="range" min={rate} max={total} step={1} value={end} aria-label="Clip end" aria-valuetext={seconds(end)}
      onChange={e=>{const n=+e.target.value;select({start:Math.max(n-max,Math.min(start,n-rate)),end:n})}}
      onKeyDown={e=>{if(e.key==="ArrowRight" || e.key==="ArrowLeft"){e.preventDefault();const n=Math.max(rate,Math.min(total,end+(e.key==="ArrowRight"?1:-1)*rate/10));select({start:Math.max(n-max,Math.min(start,n-rate)),end:n})}}}/><span>{seconds(end)}</span></label>
    <output>{seconds(end-start)} selected</output>{error && <p role="alert">{error}</p>}
  </div>
}
