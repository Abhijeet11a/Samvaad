import { timed } from "./deadline.ts"
import { Progress } from "./Progress"
import {useEffect, useRef, useState, type ReactNode} from "react"
import {ArrowRight, ArrowUpRight, AudioLines, BookOpen, FileText, Languages, Moon, Play, Sparkles, Sun, X} from "lucide-react"
import {publicStudio, authPaused, apiFetch, markDirty, type Account} from "./session"
import { Select } from "./Select"
import { pagePaths } from "./InfoPage"
import {excessWords, limit} from "./script"
import {version} from "./version"
import {toggleTheme, useLandingMotion} from "./landingMotion"
import "./landing.css"

type Props = {
  lockedPreview:boolean, availability:string, account?:Account, accountButton:ReactNode, feedback:ReactNode,
  create:boolean, setCreate:(value:boolean)=>void, home:()=>void, phase:string, text:string, onText:(text:string)=>void, onSubmit:()=>void, busy:boolean, error:string,
  theme:"light"|"dark", onTheme:()=>void, tools:ReactNode, onDelete:()=>void, onCancel:()=>void,
  live:boolean, refresh:()=>void, languages:string[], onSample:(text:string)=>void,
  navigate:(path:string)=>void, format:"wav"|"mp3", onFormat:(format:"wav"|"mp3")=>void, onEdit:()=>void
}

const sample = `The cab honked twice. Aarav stood at the door, suitcase in one hand, his mother beside him.

Aarav: [Nervously] Maa, what if I get to Mumbai and they realise they hired the wrong guy?

Maa: [Laughs] Then who sat through six interviews? Your father?

Aarav: He did help. He switched off the mixer for the last one.

Maa: [Softly] Remember your first day of school? I stood outside the gate till lunch.

Aarav: You said you went home.

Maa: [Pause] I lied.

Aarav: [Softly] Maa, you can let go now.

Maa: Beta, look down.

He was still holding the corner of her dupatta. Aarav let go, hugged her tight, and stepped outside.`
const repo = "https://github.com/Abhijeet11a/Samvaad"
const columns = {Product:["How it works","Features","FAQ","Live demo","Pricing"],About:["About Samvaad","Contact","GitHub"],Legal:["Privacy policy","Terms of use","Data deletion"]}
const languageNames = new Intl.DisplayNames(["en"],{type:"language"})
const display = (code:string)=>code==="od-IN" ? "Odia" : languageNames.of(code.split("-")[0])
const brief = {idea:"",genre:"",language:"en-IN",cast:"",direction:""}
export function Wordmark({home}:{home:()=>void}){
  return <a href="/" className="wordmark home-link" onClick={e=>{e.preventDefault();home()}}><AudioLines/>Samvaad <span lang="hi">संवाद</span></a>
}

export function Landing(p:Props) {
  const {create,setCreate} = p
  const [form,setForm] = useState(brief)
  const [info,setInfo] = useState("")
  const [writing,setWriting] = useState(false)
  const [problem,setProblem] = useState("")
  const [draft,setDraft] = useState<string>()
  const root = useRef<HTMLDivElement>(null)
  const demo = useRef<HTMLDialogElement>(null)
  const [showFilm, setShowFilm] = useState(false)
  function openDemo() {
    setShowFilm(true)
    demo.current?.showModal()
  }
  const dialog = useRef<HTMLDialogElement>(null)
  const request = useRef<AbortController|null>(null)
  useLandingMotion(root,create,info)
  useEffect(()=>{ if (info) dialog.current?.showModal() },[info])
  useEffect(()=>()=>request.current?.abort(),[])
  const hosted = p.lockedPreview
  const pending = writing || p.busy
  const value = create ? draft ?? form.idea : p.text
  const max = create && draft===undefined ? 2000 : limit
  const count = Array.from(value).length
  const over = create ? 0 : excessWords(value, p.account)
  const generating = create && draft===undefined
  function replace(text:string) {
    if (p.text && !confirm("Replace the current script? Your edits will be lost.")) return
    if (text===sample && !create) p.onSample(text)
    else p.onText(text)
    setCreate(false)
    setDraft(undefined)
    setProblem("")
  }
  async function write(){
    setWriting(true)
    setProblem("")
    const controller = request.current = new AbortController()
    try {
      await timed(95000, controller.signal, async signal=>{
        const response = await apiFetch("/api/write",{method:"POST",body:JSON.stringify(form),
          headers:{"Content-Type":"application/json"},signal})
        const data = await response.json()
        if (!response.ok) throw Error(typeof data.detail==="string" ? data.detail : "Check your idea and try again.")
        if (!controller.signal.aborted) setDraft(data.text)
      })
    } catch(e) {
      if (!controller.signal.aborted) setProblem((e as Error).message)
    } finally { setWriting(false); p.refresh() }
  }
  function action(){
    if (generating) void write()
    else if (draft!==undefined && create) replace(draft)
    else p.onSubmit()
  }
  const link = (name:string)=> <a key={name} href={pagePaths[name]} onClick={e=>{
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    p.navigate(pagePaths[name])
  }}>{name}</a>
  const guest = publicStudio && p.account?.signedIn===false
  return <div className="welcome" ref={root}>
    <div className="opening">
      <div className={publicStudio?"mast public-mast":"mast"}><Wordmark home={p.home}/><div>
        <button className="language-toggle" aria-label={(p.languages.length || 11)+" languages"} onClick={()=>setInfo("Languages")}><Languages/><span>{p.languages.length || 11} languages</span></button>
        {p.feedback}
        <button className="theme-toggle" aria-label={"Switch to "+(p.theme==="light"?"dark":"light")+" mode"} onClick={()=>toggleTheme(p.onTheme)}>{p.theme==="light"?<Moon/>:<Sun/>}</button>
        {publicStudio && <div className="identity-slot">
          {p.account?.signedIn ? p.accountButton : guest ? <a href="/login" onClick={event=>{
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
            event.preventDefault()
            p.navigate("/login")
          }}>Log in</a> : p.accountButton}
        </div>}
      </div></div>
      <div className="intro" role="main">
        <div className="headline"><h1>Give your script a <em>voice.</em></h1>
          <p>Turn dialogue and narration into a complete audio story.</p></div>
        <div className="modes" role="group" aria-label="Script source">
          {[false,true].map(option=><button key={String(option)} disabled={pending || (hosted && option)} aria-pressed={create===option}
            onClick={()=>{setCreate(option);setProblem("")}}>{option?<Sparkles/>:<FileText/>}{option?"Create a new script":"Use an existing script"}</button>)}
        </div>
        <div className="composer" onPointerMove={e=>{
          if (e.pointerType!=="mouse" || !matchMedia("(prefers-reduced-motion:no-preference)").matches) return
          const box=e.currentTarget.getBoundingClientRect()
          e.currentTarget.style.setProperty("--glow-x",e.clientX-box.left+"px")
          e.currentTarget.style.setProperty("--glow-y",e.clientY-box.top+"px")
        }}>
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
              <label>Language<Select aria-label="Draft language" value={form.language} disabled={pending}
                onChange={language=>setForm({...form,language})}
                options={p.languages.map(value=>({value,label:display(value)||value}))}/></label>
              {(["genre","cast","direction"] as const).map((key,i)=><label key={key}>{["Genre","Cast","Direction"][i]}
                <input autoComplete="off" maxLength={i?400:80} placeholder={["Mystery","Two friends","Quiet, intimate"][i]} disabled={pending} value={form[key]}
                  onChange={e=>{markDirty(true);setForm({...form,[key]:e.target.value})}}/></label>)}
            </div>}
            {p.account && <div className="word-balance">
              {p.account.unlimited ? <span>Unlimited account words</span> :
                <span>{p.account.remaining.toLocaleString()} {p.account.signedIn?"account":"guest"} {p.account.remaining===1?"word":"words"} left</span>}
              {over>0 && <span role="status">Script estimate exceeds your balance by {over} {over===1?"word":"words"}. Shorten the script to generate audio.</span>}
              {!authPaused && p.account.remaining===0 && !p.account.signedIn && <span>Log in for a separate allowance.</span>}
            </div>}
            <div className="meta"><span role="status">{hosted ? "Browser-only preview. Sign-in and audio generation are unavailable." :
              !p.live ? p.availability==="checking" ? "Checking audio availability…" :
                <>{p.availability} <button className="retry-audio" type="button" onClick={p.refresh}>Check again</button></> :
              generating ? "Drafting sends this brief to Sarvam." :
              !create && "Generating sends script and direction to Sarvam for AI processing."}</span>
              <span role={count>max?"alert":undefined}>{count.toLocaleString()} / {max.toLocaleString()}</span></div>
          </div>
          {pending && <div className="waiting"><Progress label={writing?"Drafting with Sarvam…" : p.phase || "Finding speakers and narration…"}/></div>}
          <div className="compose-actions">
            {!create ? p.tools : draft!==undefined ? <button onClick={()=>{if(confirm("Discard this draft and return to your idea?"))setDraft(undefined)}}>Edit idea</button> : <span>Review before use</span>}
            {!create && <div className="format-switch" role="group" aria-label="Download format">
              {(["mp3","wav"] as const).map(f=><button key={f} disabled={pending}
                aria-pressed={p.format===f} onClick={()=>p.onFormat(f)}>{f.toUpperCase()}</button>)}
            </div>}
            {pending?<button className="outline" onClick={()=>writing?request.current?.abort():p.onCancel()}>Cancel</button>:
              <button className="press" disabled={over>0 || !value.trim() || count>max || ((generating || !create) && !p.live)} onClick={action}>
                {generating?"Draft script":create?"Use this draft":"Generate audio"} <ArrowRight/></button>}
          </div>
        </div>
        <div className="below">
          {new URLSearchParams(location.search).get("signIn")==="failed" && !p.account?.signedIn &&
            <p role="alert">Sign-in didn’t finish. Return to your original tab to try again.</p>}
          {(problem || p.error) && <p role="alert">{problem || p.error}</p>}
          <div>{!create && <button disabled={pending} onClick={()=>replace(sample)}><BookOpen/>Try a sample</button>}
            <button className="watch-demo" onClick={openDemo}><Play/>Watch Demo</button>
            {!hosted && !create && !!p.text.trim() && <button disabled={pending} onClick={p.onEdit}>Edit in studio</button>}</div>
        </div>
      </div>
    </div>
    <div className="foot" role="contentinfo">
      <div className="columns"><div><Wordmark home={p.home}/><p>Every character deserves a voice.</p></div>
        {Object.entries(columns).map(([title,items])=><div key={title}><h2>{title}</h2>
          {items.map(name=>name==="Live demo"?<button key={name} onClick={openDemo}>{name}<Play/></button>:
            name==="Contact" || name==="GitHub"?<a key={name} href={repo+(name==="Contact"?"/issues":"")} target="_blank" rel="noreferrer">{name}<ArrowUpRight/></a>:link(name))}</div>)}
      </div>
      <p>© 2026 Samvaad · Made in India · Powered by Sarvam AI · <a href="/releases" onClick={e=>{e.preventDefault();p.navigate("/releases")}}>{version}</a></p>
    </div>
    <dialog ref={demo} className="demo-player" aria-labelledby="demo-title"
      onClose={event=>{
        event.currentTarget.querySelector("video")?.pause()
        setShowFilm(false)
      }}
      onClick={event=>{if (event.target===event.currentTarget) demo.current?.close()}}>
      <div className="demo-heading">
        <AudioLines aria-hidden="true"/>
        <h2 id="demo-title">Samvaad demo</h2>
        <span>1:50</span>
        <button aria-label="Close demo" onClick={()=>demo.current?.close()}><X/></button>
      </div>
      {showFilm && <video aria-label="Samvaad demo video" controls playsInline preload="metadata"
        poster="/assets/samvaad-demo.jpg" src="/assets/samvaad-demo.mp4">
        <track kind="captions" src="/assets/samvaad-demo.vtt" srcLang="en" label="English, Hindi &amp; Tamil (translated)"/>
      </video>}
    </dialog>
    <dialog className="info" ref={dialog} aria-labelledby="info-title" onClose={()=>setInfo("")}>
      <button aria-label="Close" onClick={()=>dialog.current?.close()}><X/></button>
      <h2 id="info-title">{info}</h2>
      <p>{p.languages.length?p.languages.map(display).join(" · "):"Language catalog unavailable. Check local services."}</p>
    </dialog>
  </div>
}
