import { useLayoutEffect, useRef, type MouseEvent } from "react"
import { ArrowLeft, ArrowUpRight, AudioLines } from "lucide-react"
import { version } from "./version"

type Page = {path:string, title:string, lead:string, sections:[string,string][]}
const pages:Page[] = [
  {path:"/how-it-works", title:"How it works", lead:"Start with a few lines. Your first listen is a complete scene, with the studio ready for any changes.",sections:[
    ["01   Write or import","Paste text or choose Try a sample. You can also open a UTF-8 TXT or Markdown file, extract a scanned PDF, dictate a short note or draft from an idea. Review imported words and speaker names before continuing."],
    ["02   Mark the voices","Start each speaker on a new line. Write “Mira: [Softly] Are you awake?” and then “Dev: Hmm… I am now.” Leave narration without a name. Keep names consistent when a character returns."],
    ["03   Generate audio","Choose MP3 for a compact file or WAV for editing. Generate audio sends your script for AI processing. Samvaad interprets the dialogue, assigns voices and prepares the recordings. You can cancel while work is in progress."],
    ["04   Listen and refine","Play the result. To change a reading, open the studio, choose the line and adjust its delivery, language or voice. Use Play story to hear your changes together."],
    ["05   Keep your work","Download your mix and copy any script edits before leaving. Refreshing starts a fresh session. To send the audio elsewhere, use file sharing when your browser supports it."]
  ]},
  {path:"/features",title:"Features",lead:"A first pass for the whole story, with precise control over individual lines.",sections:[
    ["Bring in a scene","Type, paste, import text or extract a scanned PDF. Record a voice note and listen before transcription. If you start from a brief, include the setting, characters and the feeling you want."],
    ["Direct dialogue","Automatic direction suggests a cast and delivery. Keep interjections in the dialogue and put stage directions in brackets. Review mixed-language lines in the studio, especially names and borrowed words."],
    ["Compare readings","Choose another voice or adjust a single line’s direction. Listen to alternatives before settling on a reading. Speech recognition can flag potential differences, but your ears make the final call."],
    ["Translate without losing the original","Preview a line or a whole story in another language. Edit the wording before saving a separate version. Check idioms, character names and culturally specific references."],
    ["Mix and export","Arrange audio on the timeline, adjust fades and leave room for a reaction. Export WAV for further production or MP3 for sharing. Keep the tab open until the download is complete."]
  ]},
  {path:"/faq",title:"FAQ",lead:"Answers for writing, generating and keeping your story.",sections:[
    ["How do I separate speakers?","Use one speaker per line with a name followed by a colon. Keep spelling consistent. Text without a speaker name is treated as narration."],
    ["Can I mix languages?","Yes. Check the recommended language for each line, especially when Hindi is written in Latin script. Adjust the language or pronunciation if a suggestion misses the meaning."],
    ["Why is generation unavailable?","New speech, translation and other AI tools need a working connection to Sarvam. Availability can also be temporarily limited. Keep a copy of the script and try again later. You can still import local text and edit."],
    ["Why is a voice different from what I expected?","A direction is guidance. Delivery varies by voice and language. Try a short, specific note, listen to the line in context and compare another reading."],
    ["What if a PDF is unreadable?","Use clear scans and check that pages are upright. Upload one PDF up to 4 MB. If extraction misses text, correct it in the preview or paste plain text instead."],
    ["Which file should I download?","MP3 uses less space. WAV avoids another lossy encoding step and works well in audio editors. Play the downloaded file before closing your session."],
    ["Can I come back tomorrow?","Sessions are temporary and last up to two hours. A new tab or reload starts fresh. Download audio and copy your script before you leave."]
  ]},
  {path:"/about",title:"About Samvaad",lead:"Samvaad means dialogue. The studio is built around the exchange between voices.",sections:[
    ["From page to performance","A pause before an answer can change a scene. Samvaad helps writers, educators and audio creators hear a script before deciding how to shape each moment."],
    ["Made for multilingual stories","Dialogue often moves between languages. Keep the words you wrote, review the suggested voices and listen closely to the way a character changes languages."],
    ["An evolving preview","This release runs with local studio services and uses Sarvam for cloud AI tools. Output can miss context, rhythm and pronunciation. Review it before sharing."],
    ["Help improve the studio","Use the project’s GitHub issues to report a problem with a short fictional example, browser version and steps to reproduce it. Leave out personal details, recordings and credentials."]
  ]},
  {path:"/pricing",title:"Pricing",lead:"Samvaad is currently free to use. No paid plans have been introduced.",sections:[
    ["What’s included","You can write, import and edit scripts, work with available voices and download finished audio in MP3 or WAV. There is no Samvaad sign-up or checkout in this preview."],
    ["When tools are busy","Cloud features depend on service availability. If a tool is temporarily unavailable, save your text and try again later. Local text editing remains available."],
    ["Future changes","If plans change, we’ll update this page with what’s included and when the changes take effect."]
  ]},
  {path:"/privacy",title:"Privacy policy",lead:"This preview runs without a login. Each tab starts a temporary studio session.",sections:[
    ["Your session","The local server holds your scripts, cast, direction, job state and recordings temporarily. Projects and preferences are not saved in browser storage. Render jobs can use temporary files on this computer."],
    ["What stays local","Typing, editing and reading TXT or Markdown files do not send those files to Sarvam. Recording a voice note uses the microphone after browser permission. You can listen before choosing transcription."],
    ["What goes to Sarvam","AI drafting, direction, language processing, synthesis, translation and review can send the relevant text, speaker context and directions. Document extraction sends the PDF. Transcription and verification send audio. Sarvam processes submitted content under its own terms. Avoid confidential or sensitive material."],
    ["Retention and cancellation","Sessions expire after two hours. Reloading starts a fresh one. A local activity record retains request times. Cancelling stops further work where possible, but processing that already started may finish."],
    ["Your choices","Use Data deletion to end the session early. Downloads and files shared with other apps remain under your control. External links open services with their own privacy policies. Never submit private content in a public issue."]
  ]},
  {path:"/terms",title:"Terms of use",lead:"Use Samvaad responsibly and review synthetic audio before you publish or share it.",sections:[
    ["Permission to use content","Only upload or record material you are entitled to process. Get permission for other people’s personal information and recordings. Make sure you can send the material to external AI services before using those tools."],
    ["Responsible use","Do not impersonate others deceptively, mislead listeners, harass people or distribute unlawful material. Respect privacy, copyright and applicable disclosure requirements for synthetic media."],
    ["Check your results","AI output can omit words, change meaning or mispronounce a name. You are responsible for reviewing your script, translations and audio and confirming you have the rights needed for your intended use."],
    ["Availability and changes","This preview can change or become unavailable. Avoid attempts to bypass safeguards or disrupt other sessions. Keep your own copies of any files or text you need."],
    ["Questions","Contact the project through GitHub issues for general questions. Use a fictional example in public reports and keep private information out of screenshots."]
  ]},
  {path:"/data-deletion",title:"Data deletion",lead:"End this temporary session and discard its scripts, cast and generated takes.",sections:[
    ["Before deleting","Download finished audio and copy any script you want to keep. Deleting a session cannot be undone. Work in another tab belongs to a separate session."],
    ["Delete now","The button below asks the local studio to clear the current session. Allow running work to stop. A request already sent to Sarvam may still finish."],
    ["If you close the tab","The browser requests cleanup when you leave, but delivery can fail. Sessions expire after two hours and the server checks for expired data every 30 seconds. A forced shutdown can leave temporary render files."],
    ["What remains","This action does not delete downloaded files, shared copies, earlier local studio data, request timestamps or content already submitted to another service. Manage local copies on your device and contact the relevant service about its retention policy."]
  ]},
  {path:"/releases",title:"Release history",lead:"How Samvaad grew from a script reader into a multilingual audio studio.",sections:[
    [version+"   Automatic production","Choose an output format at the composer and generate a complete story. Open the studio to adjust individual lines or prepare missing audio with Play story. File import now includes drag and drop and an editable preview. Dedicated help pages and browser history keep navigation in one session."],
    ["v0.4.0   Script-first composer","The opening screen introduced script entry, sample dialogue and drafting from a brief. Temporary tab sessions replaced automatic project recovery. Export jobs can run in the background while you edit, with cancellation and file sharing where supported."],
    ["Stage 3   Editing and export","Added PDF extraction, voice-note transcription, translation previews, direction review and speech verification. Character waveforms, clip timing, fades and local WAV and MP3 rendering brought the mix into the studio."],
    ["Stage 2   Casting and playback","Introduced recurring characters, multilingual line settings, queued synthesis, reusable takes, comparison and full-story playback."],
    ["Stage 1   Script breakdown","The first version separated narration from dialogue, suggested performance directions and made voice samples playable."]
  ]}
]
export const pagePaths:Record<string,string> = Object.fromEntries(pages.map(page=>[page.title,page.path]))

export function InfoPage({path,navigate,onDelete}:{path:string,navigate:(path:string)=>void,onDelete:()=>void}) {
  const page=pages.find(item=>item.path===path)
  const title=useRef<HTMLHeadingElement>(null)
  useLayoutEffect(()=>{
    const previous=document.title
    document.title=(page?.title || "Page unavailable")+" · Samvaad"
    window.scrollTo(0,0)
    title.current?.focus({preventScroll:true})
    return ()=>{document.title=previous}
  },[page])
  function route(e:MouseEvent<HTMLAnchorElement>) {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    navigate(e.currentTarget.pathname)
  }
  return <div className="welcome guidebook">
    <div className="mast"><a href="/" className="wordmark home-link" onClick={route}><AudioLines/>Samvaad <span lang="hi">संवाद</span></a>
      <a href="/" onClick={route}><ArrowLeft/>Composer</a></div>
    <main>
      <nav aria-label="Studio guide">{pages.map(item=><a key={item.path} href={item.path} onClick={route}
        aria-current={item===page?"page":undefined}>{item.title}</a>)}</nav>
      <article>
        <h1 tabIndex={-1} ref={title}>{page?.title || "Page unavailable"}</h1>
        <p>{page?.lead || "Choose a guide or return to the composer."}</p>
        {page?.sections.map(([heading,text])=><section key={heading}><h2>{heading}</h2><p>{text}</p></section>)}
        {path==="/data-deletion" && <button className="outline" onClick={onDelete}>Delete now</button>}
        {path==="/privacy" && <a href="/data-deletion" onClick={route}>Data deletion <ArrowUpRight/></a>}
        {["/about","/terms"].includes(path) && <a href="https://github.com/Abhijeet11a/Samvaad/issues" target="_blank" rel="noreferrer">Contact via GitHub <ArrowUpRight/></a>}
        <a href="/" onClick={route}><ArrowLeft/>Return to composer</a>
      </article>
    </main>
  </div>
}
