import { randomId } from "./randomId.ts"
import { Select } from "./Select"
import { useState } from "react"
import { Pause, Play, Plus, Trash2 } from "lucide-react"
import { activeJob, baseVoice, castVoice, compatible, voiceLabel, type Character, type Catalog, type Project, type Line, type Job } from "./script"
import type { Production } from "./playback"

type Props = {
  project:Project, catalog:Catalog, production:Production, index:number, focused:string,
  confirm:(project:Project)=>void, change:(project:Project)=>void, focus:(character:string)=>void
}
const names = new Intl.DisplayNames(["en"], {type:"language"})
function languageName(code:string) {
  if (code === "od-IN") return "Odia"
  try { return names.of(code.split("-")[0]) ?? code } catch { return code }
}

export function AddCharacter({project,catalog,change,focus}:Props) {
  const [name,setName] = useState("")
  const voice = castVoice(catalog.voices,project.characters)
  const duplicate = project.characters.some(c => c.name.toLowerCase() === name.trim().toLowerCase())
  return <form className="add" onSubmit={event => {
    event.preventDefault()
    if (!name.trim() || duplicate || !voice) return
    const character = {id:randomId(),name:name.trim(),voice,language:catalog.languages[0],color:"#c8adff"}
    change({...project,characters:[...project.characters,character]})
    focus(character.id)
    setName("")
  }}>
    <input autoComplete="off" type="text" value={name} maxLength={80} placeholder="Character name" aria-label="New character name" onChange={e=>setName(e.target.value)}/>
    <button className="outline" aria-label="Add character" disabled={duplicate || !name.trim() || !voice || !catalog.languages.length}><Plus/></button>
    {!voice ? <small>Voice catalog unavailable.</small> : duplicate && <small>Already in this cast.</small>}
  </form>
}

function Choice({title,value,options,onChange,empty,format}:{
  title:string,value:string,options:string[],onChange:(v:string)=>void,empty?:string,format?:(v:string)=>string
}) {
  const items = options.map(item=>({value:item,label:format ? format(item) : item}))
  if (empty) items.unshift({value:"",label:empty})
  return <div>{title}<Select aria-label={title} value={value} disabled={!options.length} onChange={onChange} options={items}/></div>
}

function Take({job,p,selected,onSelect,current,ordinal}:{
  job:Job,p:Production,selected?:boolean,onSelect?:()=>void,current:boolean,ordinal?:number
}) {
  const playing = p.playing?.id === job.id && !p.playing.story
  const title = ordinal ? "Take " + ordinal : "Audition"
  return <div className="take">
    <button className="outline" aria-label={(playing && !p.playing?.paused ? "Pause " : "Play ") + title + " · " + voiceLabel(job.voice)} onClick={()=>p.play(job)}>
      {playing && !p.playing?.paused ? <Pause/> : <Play/>}
    </button>
    <div>
      <b>{title} · {languageName(job.language)}</b>
      <small>{voiceLabel(job.voice)}</small>
      <small>{job.emotion}{job.sound !== "none" ? " · " + job.sound : ""}{current ? "" : " · Earlier settings"}
        {playing && p.playing?.duration ? " · " + p.playing.duration.toFixed(1) + "s" : ""}
      </small>
      {onSelect && <label><input type="radio" name="preferred" aria-label={"Use " + title + " in story"} checked={selected} onChange={onSelect}/>Use in story</label>}
    </div>
  </div>
}

function Progress({job,p}:{job?:Job,p:Production}) {
  if (!job || job.state === "done") return null
  return <div className="job" role="status">
    {job.error || job.state}
    {activeJob(job) && <><progress value={job.progress} max={100} aria-label="Generation progress"/><button onClick={()=>p.cancel([job])}>Cancel</button></>}
  </div>
}

export function Controls({project,catalog,production:p,index,focused,change,focus,confirm}:Props) {
  const [all,setAll] = useState(false)
  const track = p.tracks[index]
  const {line,actor,history,pending,take} = track
  const cast = project.characters
  const character = cast.find(c=>c.id===focused) ?? actor
  const auditions = p.jobs.filter(job=>job.line === "audition-" + character?.id)
  const sample = auditions.find(j=>j.state==="done" && j.voice===character?.voice && j.language===character.language)
  const language = (focused ? character?.language : line.language || character?.language)?.split("-")[0]
  const recommended = catalog.voices.filter(v=>{
    const tag = v.split("_")[1]
    return v===character?.voice || tag===language || (tag==="enhi" && ["en","hi"].includes(language ?? ""))
  })
  const hearing = sample && p.playing?.id===sample.id && !p.playing.paused
  const shared = cast.filter(c => character && baseVoice(c.voice) === baseVoice(character.voice) && c.id !== character.id)
  const takes = history.filter(j=>j.state==="done" && j.text===line.spoken)

  function update(value:Partial<Line>) {
    change({...project,lines:project.lines.map((l,i)=>i===index ? {...l,selected:null,...value} : l)})
  }
  function modify(target:Character, value:Partial<Character>|null) {
    const characters = value ? cast.map(c=>c===target ? {...c,...value} : c) : cast.filter(c=>c!==target)
    const lines = project.lines.map(l=>l.character===target.id ? {...l,selected:null,character:value ? target.id : null} : l)
    change({...project,characters,lines})
    if (!value) focus("")
  }
  return <div className="controls">
    {character && <section>
      <div className="pair">
        <h3 style={{color:character.color}}>{character.name}</h3>
        <button aria-label={"Remove " + character.name} onClick={()=>{
          if (window.confirm("Remove " + character.name + " from the cast? Their lines will need another speaker.")) modify(character,null)
        }}><Trash2/></button>
      </div>
      <small>Applies to all {character.name} lines</small>
      <Choice title="Default language" value={character.language} options={catalog.languages} format={languageName} onChange={language=>modify(character,{language})}/>
      <div className="pair">
        <Choice title="Select voice" value={character.voice} options={all ? catalog.voices : recommended} format={voiceLabel} onChange={voice=>modify(character,{voice})}/>
        <button aria-label={hearing ? "Pause voice sample" : "Listen to voice"} disabled={!sample && (!p.canPrepare || auditions.some(activeJob))}
          onClick={()=>sample ? p.play(sample) : p.prepare("audition-"+character.id)}>{hearing ? <Pause/> : <Play/>}</button>
      </div>
      <label><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/> Show all languages</label>
      {!!shared.length && <small className="warning">Same speaker as {shared.map(c=>c.name).join(", ")}</small>}
      <Progress job={auditions[0]} p={p}/>
    </section>}
    <section>
      <div className="detail">
        <span className="eyebrow">Block {String(index+1).padStart(2,"0")} only</span>
        <div className="quote">{line.spoken}</div>
      </div>
      <Choice title="Speaker" value={line.character || ""} options={cast.map(c=>c.id)} empty="Review speaker"
        format={id=>cast.find(c=>c.id===id)!.name} onChange={character=>{update({character:character || null});focus("")}}/>
      <Choice title="Language" value={line.language} options={catalog.languages} empty={actor ? "Inherit · " + languageName(actor.language) : "Inherit"} format={languageName} onChange={language=>update({language})}/>
      <div className="pair">
        <Choice title="Emotion" value={line.emotion} options={catalog.emotions} onChange={emotion=>update({emotion})}/>
        <Choice title="Vocal sound" value={line.sound} options={catalog.sounds} onChange={sound=>update({sound})}/>
      </div>
      <button className="primary press" disabled={!actor || !!pending || (!take && !p.canPrepare)}
        onClick={()=>take ? p.play(take) : p.prepare(line.id)}>{pending ? "Preparing…" : take && p.playing?.id===take.id && !p.playing.paused ? "Pause" : "Listen"}</button>
      {take && <button className="outline" disabled={line.selected===take.id}
        onClick={()=>confirm({...project,lines:project.lines.map(l=>l===line ? {...l,selected:take.id} : l)})}>{line.selected===take.id ? "Confirmed" : "Use in story"}</button>}
      <small>{p.allowance}</small>
      <Progress job={pending || history[0]} p={p}/>
      <details>
        <summary>Delivery settings</summary>
        {([["pace",0.5,2],["pitch",-0.5,0.5],["loudness",0.1,2.5]] as const).map(([key,min,max])=>
          <label key={key}>{key[0].toUpperCase()+key.slice(1)} · {line[key]}
            <input type="range" min={min} max={max} step="0.05" value={line[key]} onChange={e=>update({[key]:Number(e.target.value)})}/>
          </label>)}
      </details>
      <details key={line.id}><summary>Direction note</summary><label>Performance notes
        <textarea value={line.direction ?? ""} maxLength={500} placeholder="Notes for this performance"
          onChange={e=>update({direction:e.target.value || null,selected:line.selected})}/>
      </label>
      <small>Notes are for review. Only the controls shape the audio.</small></details>
      {!!takes.length && <details><summary>Compare versions ({takes.length})</summary>
      <button disabled={p.blocked || !actor || !!pending} onClick={()=>p.submit([line.id],true)}>Record another version</button>
      {actor && takes.map((j,i)=><Take job={j} key={j.id} ordinal={takes.length-i} p={p} current={compatible(line,actor,j)}
        selected={j.id===take?.id} onSelect={()=>update({selected:j.id})}/>)}
      </details>}
    </section>
  </div>
}
