import { apiFetch } from "./session.ts"
export const limit = 10000
export type Mode = "local" | "sarvam"
export type Block = {
  speaker: string | null
  kind: "dialogue" | "narration"
  text: string
  direction: string | null
}
export type Analysis = { blocks: Block[], mode: Mode }

export async function readScript(file: File) {
  if (!/\.(txt|md)$/i.test(file.name)) throw Error("Choose a .txt or .md file.")
  if (file.size > limit * 4 + 3) throw Error("Import up to 10,000 characters.")
  let text: string
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
  } catch {
    throw Error("Save your script as UTF-8 text and try again.")
  }
  if (!text.trim() || text.includes("\0")) throw Error("Choose a non-empty text file.")
  if (Array.from(text).length > limit) throw Error("Import up to 10,000 characters.")
  return text
}

export function verifyAnalysis(value: Analysis, text: string, mode: Mode) {
  const optionalString = (v: unknown) => v === null || typeof v === "string"
  if (value?.mode !== mode || !Array.isArray(value.blocks) ||
      !value.blocks.every(b => b && typeof b.text === "string" &&
        ["dialogue", "narration"].includes(b.kind) &&
        optionalString(b.direction) && optionalString(b.speaker)) ||
      value.blocks.map(b => b.text).join("") !== text) {
    throw Error("The analysis did not match your script. Your original is unchanged.")
  }
  return value
}

export type Catalog = { voices:string[], languages:string[], emotions:string[], sounds:string[] }
export type Character = { id:string, name:string, voice:string, language:string, color:string }
type Delivery = { pace:number, pitch:number, loudness:number }
export type Line = Omit<Block,"speaker"> & Delivery & {
  id:string, spoken:string, character:string|null, language:string, emotion:string, sound:string, selected:string|null
}
export type Project = {
  id:string, title:string, revision:number, text:string, mode:Mode, characters:Character[], lines:Line[]
}
export type Job = Delivery & {
  id:string, line:string, state:"queued"|"running"|"done"|"failed"|"cancelled", text:string,
  voice:string, language:string, emotion:string, sound:string, error:string|null, progress:number
}

export const baseVoice = (voice:string) => voice.split("_")[0]
export function voiceLabel(voice:string) {
  const [name,language,...style] = voice.split("_")
  const title = (word:string) => word.charAt(0).toUpperCase() + word.slice(1)
  return [title(name),language?.toUpperCase(),style.map(title).join(" ")].filter(Boolean).join(" · ")
}
export function castVoice(voices:string[], cast:Character[]) {
  return voices.find(v=>!cast.some(c=>baseVoice(c.voice)===baseVoice(v))) ??
    voices.find(v => !cast.some(c => c.voice === v)) ?? voices[0]
}

export function compatible(line:Line, actor:Character, take:Job) {
  return take.line === line.id && take.text === line.spoken && actor.voice === take.voice &&
    line.pace === take.pace && line.pitch === take.pitch && line.loudness === take.loudness &&
    (line.language || actor.language) === take.language && line.emotion === take.emotion && line.sound === take.sound
}

export function preferred(line:Line, actor:Character|undefined, jobs:Job[]) {
  if (!actor) return
  const done = jobs.filter(t => t.state === "done" && t.line === line.id && t.text === line.spoken)
  return done.find(t => t.id === line.selected) ?? done.find(t => compatible(line,actor,t))
}

export const activeJob = (job:Job) => job.state === "queued" || job.state === "running"

export const cancelJob = (job:Job) => api<Job>("jobs/" + encodeURIComponent(job.id) + "/cancel",{})

export async function submitJob(project:Project,line:string,force:boolean,cancelled:()=>boolean) {
  const job = await api<Job>("jobs",{
    project:project.id,revision:project.revision,line,intent:crypto.randomUUID(),force
  })
  return cancelled() && activeJob(job) ? cancelJob(job) : job
}

export async function api<T>(path:string, data?:unknown, signal?:AbortSignal):Promise<T> {
  const response = await apiFetch("/api/" + path, {
    signal:signal ? AbortSignal.any([signal,AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000),
    ...(data === undefined ? {} : {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)})
  })
  const result = await response.json().catch(() => null)
  if (!response.ok || !result) throw Error(typeof result?.detail === "string" ? result.detail : "Studio unavailable. Try again.")
  return result
}

// Textarea selection offsets use UTF-16, including surrogate pairs.
export function speechRange(lines:Line[], index:number) {
  const line = lines[index]
  const normalize = (s:string)=>s.replace(/\r\n?/g,"\n")
  const offset = normalize(lines.slice(0,index).map(item=>item.text).join("")).length
  const text = normalize(line.text)
  const spoken = normalize(line.spoken)
  const local = spoken ? text.lastIndexOf(spoken) : -1
  return local < 0 ? [offset,offset+text.trimEnd().length] :
    [offset+local,offset+local+spoken.length]
}
