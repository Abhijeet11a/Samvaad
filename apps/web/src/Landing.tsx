import {useEffect, useRef, useState, type ReactNode} from "react"
import {ArrowRight, ArrowUpRight, AudioLines, BookOpen, FileText, Languages, Moon, Sparkles, Sun, X} from "lucide-react"
import {apiFetch, markDirty} from "./session"
import {limit, type Mode} from "./script"
import {version} from "./version"
import {toggleTheme, useLandingMotion} from "./landingMotion"
import "./landing.css"

type Props = {
  text:string, onText:(text:string)=>void, onSubmit:()=>void, busy:boolean, error:string,
  theme:"light"|"dark", onTheme:()=>void, tools:ReactNode, onDelete:()=>void, onCancel:()=>void,
  live:boolean, refresh:()=>void, mode:Mode, onMode:(mode:Mode)=>void, languages:string[], remaining?:number|null
}

const sample = `The station clock strikes midnight.

Aanya: You came. I thought I’d missed you.

Kabir: I promised I would.

Aanya: And the last train?

Kabir: Let it go. We have the whole night.`
const repo = "https://github.com/Abhijeet11a/Samvaad"
const topics:Record<string,string[]> = {
  "How it works":["Start with a script or describe an idea. Put each speaker on a new line, with a colon after their name. Leave narration unlabelled.",
    "Open the studio to assign voices, adjust delivery and generate takes. Arrange them on the timeline and download your mix before leaving."],
  Features:["Draft with Sarvam 105B, extract a scanned PDF or dictate a voice note. Review every word before opening the studio.",
    "Cast recurring characters, translate a scene, check direction and verify spoken words. Compare readings, overlap clips, add fades and export WAV or MP3."],
  FAQ:["Can I work offline? With the local services running, you can parse text and edit without sending it to Sarvam. AI tools and new voices need provider access.",
    "Can I resume tomorrow? Sessions last up to two hours. Reloading starts fresh. Copy your text and download audio you want to keep."],
  Pricing:["Free preview, subject to available resources. Each two-hour session supports 12 scripts of up to 10,000 characters each and 128 MiB of take audio. Upload PDFs up to 4 MB or record up to 25 seconds.",
    "Live requests draw from a shared local allowance. Your Sarvam account may incur charges based on usage. The request counter is not a credit balance."],
  "About Samvaad":["Samvaad (संवाद) is a voice studio for storytellers. Direct dialogue, narration and pacing together, one line at a time.",version],
  Changelog:[version+" · Script-first studio","Start with an idea or a finished scene. Review AI drafts, work in a temporary session and export in the background. Share finished files where supported."],
  "Privacy policy":["No account, cookies or browser storage for projects or preferences. The studio keeps scripts, cast, recordings and jobs temporarily on the local server. Rendering uses temporary files. The shared usage counter retains request times.",
    "Local analysis stays on this machine. AI actions send relevant text, directions, documents or audio to Sarvam for processing. Sarvam’s own retention terms apply. Sent requests may finish and incur charges after cancellation. Avoid sensitive material."],
  "Terms of use":["Use only text, documents and voices you have permission to use. Do not impersonate people deceptively. Review AI output for errors and rights before sharing.",
    "This preview can change or become unavailable. Keep your own copies. You are responsible for provider usage and any files you choose to share."],
  "Data deletion":["Delete now closes this session and discards its work. Closing the tab also requests cleanup, but delivery is not guaranteed. Sessions expire after two hours. The server checks for expired data every 30 seconds. A forced shutdown can leave temporary render files.",
    "This does not remove downloads, older local studio data or copies already sent to Sarvam or shared with other apps."]
}
const columns = {Product:["How it works","Features","FAQ","Live demo","Pricing"],About:["About Samvaad","Contact","GitHub","Changelog"],Legal:["Privacy policy","Terms of use","Data deletion"]}
const languageNames = new Intl.DisplayNames(["en"],{type:"language"})
const display = (code:string)=>code==="od-IN" ? "Odia" : languageNames.of(code.split("-")[0])
const brief = {idea:"",genre:"",language:"en-IN",cast:"",direction:""}
function Wordmark(){
  return <div className="wordmark"><AudioLines/>Samvaad <span lang="hi">संवाद</span></div>
}

export function Landing(p:Props) {
  const [create,setCreate] = useState(false)
  const [form,setForm] = useState(brief)
  const [info,setInfo] = useState("")
  const [writing,setWriting] = useState(false)
  const [problem,setProblem] = useState("")
  const [draft,setDraft] = useState<string>()
  const root = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const request = useRef<AbortController|null>(null)
  useLandingMotion(root,create,info)
  useEffect(()=>{ if (info) dialog.current?.showModal() },[info])
  useEffect(()=>()=>request.current?.abort(),[])
  const pending = writing || p.busy
  const value = create ? draft ?? form.idea : p.text
  const max = create && draft===undefined ? 2000 : limit
  const count = Array.from(value).length
  const generating = create && draft===undefined
  function replace(text:string) {
    if (p.text && !confirm("Replace the current script? Your edits will be lost.")) return
    p.onText(text)
    setCreate(false)
    setDraft(undefined)
    setProblem("")
  }
  async function write(){
    setWriting(true)
    setProblem("")
    const controller = request.current = new AbortController()
    try {
      const response = await apiFetch("/api/write",{method:"POST",body:JSON.stringify(form),
        headers:{"Content-Type":"application/json"},signal:AbortSignal.any([controller.signal,AbortSignal.timeout(95000)])})
      const data = await response.json()
      if (!response.ok) throw Error(typeof data.detail==="string" ? data.detail : "Check your idea and try again.")
      if (!controller.signal.aborted) setDraft(data.text)
    } catch(e) {
      if (!controller.signal.aborted) setProblem((e as Error).message)
    } finally { setWriting(false); p.refresh() }
  }
  function action(){
    if (generating) void write()
    else if (draft!==undefined && create) replace(draft)
    else p.onSubmit()
  }
  const link = (name:string)=> <button key={name} onClick={()=>setInfo(name)}>{name}</button>
  return <div className="welcome" ref={root}>
    <div className="opening">
      <div className="mast"><Wordmark/><div>
        <button onClick={()=>setInfo("Languages")}><Languages/>{p.languages.length || 11} languages</button>
        <button aria-label={"Switch to "+(p.theme==="light"?"dark":"light")+" mode"} onClick={e=>toggleTheme(e,p.onTheme)}>{p.theme==="light"?<Moon/>:<Sun/>}</button>
      </div></div>
      <div className="intro" role="main">
        <div className="headline"><h1>Give your script a <em>voice.</em></h1>
          <p>Cast characters, direct every line and mix your scene.</p></div>
        <div className="modes" role="group" aria-label="Script source">
          {[false,true].map(option=><button key={String(option)} disabled={pending} aria-pressed={create===option}
            onClick={()=>{setCreate(option);setProblem("")}}>{option?<Sparkles/>:<FileText/>}{option?"Create a new script":"Use an existing script"}</button>)}
        </div>
        <div className="composer">
          <div className="writing-area">
            {create && draft!==undefined && <p role="status">Draft ready · Edit before using this script.</p>}
            <textarea autoComplete="off" spellCheck={false} aria-label={generating?"Story idea":create?"Edit draft":"Script"} value={value} readOnly={pending}
              placeholder={generating?"Describe your scene. Who’s speaking, and what happens?":"Paste or type your script here…\n\nMira: Did you hear that?\nDev: Only the rain."}
              onChange={e=>{
                const text=e.target.value
                if (!create) p.onText(text)
                else { markDirty(true); if (generating) setForm({...form,idea:text}); else setDraft(text) }
              }}/>
            {generating && <div className="brief">
              <label>Language<select value={form.language} disabled={pending} onChange={e=>setForm({...form,language:e.target.value})}>
                {p.languages.map(code=><option key={code} value={code}>{display(code)}</option>)}</select></label>
              {(["genre","cast","direction"] as const).map((key,i)=><label key={key}>{["Genre","Cast","Direction"][i]}
                <input autoComplete="off" maxLength={i?400:80} placeholder={["Mystery","Two friends","Quiet, intimate"][i]} disabled={pending} value={form[key]}
                  onChange={e=>{markDirty(true);setForm({...form,[key]:e.target.value})}}/></label>)}
            </div>}
            <div className="meta"><span>{generating?(p.live?"Sarvam 105B · 1 live request":"Sarvam writing unavailable · Check allowance") :
              !create && <label><input type="checkbox" disabled={pending || (!p.live && p.mode==="local")} checked={p.mode==="sarvam"}
                onChange={e=>p.onMode(e.target.checked?"sarvam":"local")}/> Sarvam direction {p.mode==="sarvam"?"· 1 live request":!p.live?"· offline":""}</label>}</span>
              <span role={count>max?"alert":undefined}>{count.toLocaleString()} / {max.toLocaleString()}</span></div>
            {(generating || (!create && p.mode==="sarvam")) && p.live &&
              <small>Sending to Sarvam uses credits · {p.remaining} local requests left</small>}
          </div>
          {pending && <div className="waiting" role="status">{writing?"Drafting with Sarvam…":"Finding speakers and narration…"}</div>}
          <div className="compose-actions">
            {!create ? p.tools : draft!==undefined ? <button onClick={()=>{if(confirm("Discard this draft and return to your idea?"))setDraft(undefined)}}>Edit idea</button> : <span>Review before use</span>}
            {pending?<button className="outline" onClick={()=>writing?request.current?.abort():p.onCancel()}>Cancel</button>:
              <button className="press" disabled={!value.trim() || count>max || (generating && !p.live)} onClick={action}>
                {generating?"Draft script":create?"Use this draft":"Open studio"} <ArrowRight/></button>}
          </div>
        </div>
        <div className="below">
          {(problem || p.error) && <p role="alert">{problem || p.error}</p>}
          <div>{!create && <button disabled={pending} onClick={()=>replace(sample)}><BookOpen/>Try a sample</button>}{link("How it works")}</div>
          <p>Temporary session · Reloading clears your work. {link("Privacy policy")}</p>
        </div>
      </div>
    </div>
    <div className="foot" role="contentinfo">
      <div className="columns"><div><Wordmark/><p>Every character deserves a voice.</p></div>
        {Object.entries(columns).map(([title,items])=><div key={title}><h2>{title}</h2>
          {items.map(name=>name==="Live demo"?<span key={name}>Live demo · Coming soon</span>:
            name==="Contact" || name==="GitHub"?<a key={name} href={repo+(name==="Contact"?"/issues":"")} target="_blank" rel="noreferrer">{name}<ArrowUpRight/></a>:link(name))}</div>)}
      </div>
      <p>© 2026 Samvaad · Made in India · Powered by Sarvam AI · {version}</p>
    </div>
    <dialog className="info" ref={dialog} aria-labelledby="info-title" onClose={()=>setInfo("")}>
      <button aria-label="Close" onClick={()=>dialog.current?.close()}><X/></button>
      <h2 id="info-title">{info}</h2>
      {info==="Languages"?<p>{p.languages.length?p.languages.map(display).join(" · "):"Language catalog unavailable. Check local services."}</p>:topics[info]?.map(t=><p key={t}>{t}</p>)}
      {info==="Data deletion" && <button className="outline" onClick={()=>{dialog.current?.close();p.onDelete()}}>Delete now</button>}
      {info==="Privacy policy" && link("Data deletion")}
    </dialog>
  </div>
}
