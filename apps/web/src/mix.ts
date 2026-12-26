export function generationPhase(loaded:boolean, preparing:boolean, working:boolean, ready:number, total:number) {
  if (!loaded || preparing) return {label:"Checking recordings…"}
  if (ready===total && working) return {label:"Generating a new take…"}
  if (ready===total) return {label:"Loading audio…"}
  return {label:working ? "Synthesizing voices…" : "Recordings ready",done:ready,total}
}

export type Setting = {line:string, volume:number, gap:number, fade:number}
export const defaults = (line:string):Setting => ({line, volume:100, gap:0, fade:0})

export function restore(lines:string[], saved:unknown):Setting[] {
  const remaining = new Set(lines)
  const settings:Setting[] = []
  if (Array.isArray(saved)) {
    for (const entry of saved) {
      if (!entry || !remaining.has(entry.line)) continue
      const {line, volume, gap, fade} = entry
      if (![volume,gap,fade].every(Number.isInteger) || volume<0 || volume>100 ||
          gap < -10000 || gap>10000 || fade<0 || fade>2000) continue
      settings.push({line,volume,gap,fade})
      remaining.delete(line)
    }
  }
  return settings.concat(Array.from(remaining,defaults))
}

export function position(settings:Setting[], duration:(line:string)=>number) {
  let previousStart = 0, end = 0
  return settings.map(setting => {
    const start = Math.max(previousStart,Math.round(end + setting.gap))
    previousStart = start
    end = start + duration(setting.line)
    return {...setting,start,end}
  })
}

// Conservative headroom check. The actual peak depends on phase and fades.
export function mayClip(clips:{start:number,end:number,volume:number}[]) {
  const events = clips.flatMap(c=>[[c.start,c.volume],[Math.round(c.end),-c.volume]])
  events.sort(([a,v],[b,w])=>a-b || v-w)
  let sum = 0
  return events.some(([,gain])=>(sum+=gain)>100)
}

export function peaks(samples:Float32Array) {
  const columns = Math.min(800,Math.ceil(samples.length/128))
  let path = ""
  for (let i=0;i<columns;i++) {
    let peak = 0
    for (let j=Math.floor(i*samples.length/columns);j<Math.floor((i+1)*samples.length/columns);j++) {
      peak = Math.max(peak,Math.abs(samples[j]))
    }
    const height = Math.max(1,Math.round(peak*48))
    path += "M"+i+" "+(50-height)+"v"+(2*height)
  }
  return {columns,path}
}

// Set the playback clock after resume, including when a device starts slowly.
export function playbackOrigin(now:number,baseLatency:number) {
  return now + Math.max(.15,baseLatency*2)
}
export function playbackWindow(origin:number,startMs:number,seekMs:number) {
  return {begin:origin+Math.max(0,startMs-seekMs)/1000,offset:Math.max(0,seekMs-startMs)/1000}
}
