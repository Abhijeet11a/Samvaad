import { useLayoutEffect, useRef, type MouseEvent } from "react"
import { ArrowLeft, ArrowUpRight, AudioLines } from "lucide-react"
import { version } from "./version"
import { authPaused } from "./session"

const accountAvailability = authPaused
  ? "Google sign-in is paused during a security review."
  : "Choose Log in at the top of the composer to see the available sign-in options."

type Page = {path:string, title:string, lead:string, sections:[string,string][]}
const pages:Page[] = [
  {path:"/how-it-works",title:"How it works",lead:"Start with one exchange you can hear clearly in your head. A short scene makes it easier to judge the voices, the pace and the space between replies before you commit to a longer recording.",sections:[
    ["01   Bring in your words","Paste your text into Use an existing script, choose Try a sample or drop a file into the composer. Import accepts UTF-8 plain text (.txt), Markdown (.md) and PDF (.pdf). The browser reads text files locally. For a scanned document, extraction sends one PDF of up to 4 MB to Sarvam. Check the preview for stray page numbers, broken lines and changes in reading order before using the text."],
    ["02   Start from a note or an idea","With Dictate, allow microphone access and record up to three minutes, including pauses. Listen before sending the recording for transcription, then correct names and add speaker labels. For a first draft, choose Create a new script, select a language and describe the scene. Try “Two sisters at a railway station. One knows the train has already left.” Choose Draft script, edit the result and select Use this draft."],
    ["03   Give each speaker a line","Write “Mira: [Whispers] Did you hear that?” on one line and “Dev: Only the rain.” on the next. Leave “The lights went out.” on a line of its own for narration. Use the same name each time a speaker returns. Put directions in brackets and keep sounds you want spoken, like “Hmm”, in the dialogue."],
    ["04   Generate the first reading","Choose MP3 or WAV and select Generate audio. This sends the script for AI processing. Samvaad separates narration and dialogue, suggests voices and interprets performance cues before preparing the individual recordings, called takes. Follow the progress in the composer as the scene comes together. Keep the tab open, even if you start something else while you wait."],
    ["05   Direct the second take","Listen to the exchange all the way through. If Mira sounds too matter-of-fact, open the studio, select her line and check the voice and language before changing the emotion or direction. Generate another take of just that line and compare it with the first. Play story lets you hear how the new reading fits Dev’s reply and can prepare missing speech."],
    ["06   Finish the scene","Use the timeline to leave a beat after the question or bring the answer in sooner. Listen across the edit, then download the mix and play the file on your device. You can also share the file where your browser supports it. Copy the revised script separately before closing or refreshing the tab. The next session starts fresh."]
  ]},
  {path:"/features",title:"Features",lead:"A scene can be right in every detail except the way one person answers a question. The studio lets you work at that scale, then hear the change in the full mix.",sections:[
    ["A cast that follows the script","Samvaad uses speaker labels to group dialogue and distinguish recurring characters from the narrator. Automatic direction gives you a starting cast. Listen to the available voice samples and check that two people in the same scene are easy to tell apart. If “Asha” and “Dr Asha” are the same person, settle on one label before generating the scene."],
    ["Language choices within a scene","A narrator might introduce a lesson in English while two characters discuss it in Hindi. Check the language on each line, especially when a character switches languages or uses Latin letters for Hindi. A short reply or a borrowed word offers little context for detection. Listen for the sound of names and technical terms before preparing the rest of the lesson."],
    ["Emotion and delivery","A cue such as “[Whispers]” gives the studio a direction for the words that follow. Try the same sentence as a warning and as a reassurance, keeping the voice and wording steady. A cue can influence the reading, but the strength of the effect varies with the voice, language and text."],
    ["One line at a time","Edit the dialogue, review its direction and generate a new take for the line you want to change. Compare the alternatives in context before choosing a reading. Speech verification can transcribe a take to help spot missing or unexpected words. Listen to the recording too, since transcription can introduce errors of its own."],
    ["Translation with room to edit","Preview a translation of one line or the whole story and edit it before saving a separate version in the session. Read the exchange aloud to check whether the reply still makes sense. A literal translation can change the formality of a greeting or give away a joke a line too early."],
    ["Timing and background rendering","Character waveforms show where each voice enters and falls silent. Move clips, adjust gaps or overlaps and use levels and fades to shape the transitions. An export can run in the background while you work in the studio. Keep the tab open until it finishes and export again if you want later edits in the file."],
    ["Audio for listening and editing","The studio mixes audio locally and exports mono sound at 24 kHz. Choose 16-bit PCM WAV if you plan to cut the scene in an editor, or 128 kbps MP3 for a smaller listening copy. Longer mixes need more browser memory. Working scene by scene also gives you a natural place to check each download."]
  ]},
  {path:"/faq",title:"FAQ",lead:"Find answers about preparing a script, choosing a reading and keeping your work when a session ends.",sections:[
    ["What can I import?","Use a UTF-8 .txt or .md file, paste plain text or select one PDF up to 4 MB. If a scan comes through out of order, check the page orientation and correct the preview. For a document with several columns, pasting the dialogue in reading order may be quicker."],
    ["How long can a script be?","Keep each script within 10,000 characters and 500 blocks of dialogue or narration. These editing limits are separate from your available words. Split a longer piece where the scene changes and keep a note of the voices you chose so you can match them in another session."],
    ["Why did two people get the same reading?","Start each turn on a new line with a name and a colon. Unlabelled text is treated as narration. Check the cast in the studio, listen to voice samples and choose a distinct voice for each role. For a mixed-language scene, also check the language of the individual line before trying another take."],
    ["Do I need an account?",`Where guest access is enabled, you can start with the guest allowance shown in the composer. A standard signed-in account has a separate word balance. Signing in does not save your projects or bring back an earlier tab. ${accountAvailability}`],
    ["How long does generation take?","A scene with many short turns can require more individual recordings than a single passage of narration. Time also depends on service availability and the work needed to mix the audio on your device. Watch the progress in the open tab. Refreshing to check on a job starts a new session."],
    ["What if generation stops halfway through?","Copy your script first. Check the connection, the message in the composer and your remaining words. In the studio, listen to the completed takes and retry the unfinished lines. If cloud tools are unavailable, you can still edit text and import local text files. Wait for service to resume before retrying, since interrupted requests can count."],
    ["Can I change a line after downloading?","While the session is open, edit the line, prepare a new take and listen to the transition on either side. Export again to include your changes. The previous download stays as it was. Choose WAV for further editing or MP3 for a smaller file you can send to a listener."],
    ["Can I reopen a project tomorrow?","A studio session lasts up to two hours and may end sooner. A new tab or a reload starts fresh. Copy your final text and download the mix before you leave. If you want to end the current session early, use Data deletion."],
    ["Where can I get help?","Use Feedback in the composer where available, or follow Contact to the public GitHub issues page. Describe the action you took, what you expected and what appeared instead. Include your browser and a short fictional example. Leave out private scripts, recordings, account details and credentials."]
  ]},
  {path:"/pricing",title:"Pricing",lead:"Samvaad is currently free to use. No paid plans have been introduced. We’ll update this page if that changes.",sections:[
    ["Your word balance","Where enabled, the standard guest allowance is 500 words. Signing in gives a standard account a separate lifetime allowance of 3,000 additional words. Using another sign-in method with the same verified email does not add another allowance. Neither allowance renews automatically. Check the composer for your current balance before starting a scene. There is no checkout."],
    ["Account availability",`${accountAvailability} You can use available guest words without signing in. The balance applies to new processing, so you can continue listening to recordings you already have in the current session even when the balance reaches zero.`],
    ["Recording and retakes","New speech counts the words spoken, including words recorded again. If you change the delivery of a ten-word reply and record it twice, those two readings use twenty words. When only one reply needs work, select that line in the studio and keep the other takes."],
    ["Monthly dubbing allowance","Guests get 2 free dubs per browser and standard signed-in users get 5 per account. Exempt accounts have no monthly dub limit. Standard allowances reset at midnight India Standard Time on the first of each month. Export a WAV in this studio session and choose 1 to 30 seconds. Each accepted job counts once. Downloading WAV and MP3 copies uses no extra dubs."],
    ["Writing and review tools","Drafting, PDF extraction, dictation, translation and verification count the words they produce. An individual line review uses one word. Automatic direction needs a positive balance but adds no separate word charge. A request can count even if you cancel it, the connection breaks or the result takes too long to return."],
    ["Making the most of a session","Editing text yourself, replaying completed takes and downloading a mix use no words. Check speaker names and listen to a short scene before recording a longer passage. Shared service limits can temporarily interrupt cloud tools even with words left. If that happens, save your text and try again later."]
  ]},
  {path:"/about",title:"About Samvaad",lead:"Samvaad means dialogue. The idea behind the studio begins with a familiar question for anyone writing a conversation. How will these words sound when someone answers back?",sections:[
    ["Hearing a second draft","On the page, “I knew” is a short reply. Spoken over the end of a question, it can sound impatient. After a long silence, the same words might sound like an admission. Samvaad gives writers a way to hear both versions while the scene is still easy to change."],
    ["Stories that move between languages","People often speak one language at home, another in class and a little of each with friends. A writer may want to keep that movement in a scene. The studio brings language and voice choices down to individual lines so you can listen for the point where a character’s way of speaking changes."],
    ["From a classroom to a listening copy","An educator can turn a lesson into a conversation and listen for places where a student needs more time to take in an answer. An audio creator can try a narrator against a small cast, then share a listening copy with a collaborator. In either case, hearing the whole exchange can reveal the line that needs rewriting."],
    ["An evolving preview","Where enabled, Samvaad uses Sarvam AI for tasks including direction and speech generation. A suggested reading can miss an implication, flatten a joke or pronounce a name incorrectly. Check the words and listen through before sharing. If something goes wrong, Feedback in the composer lets you describe the steps and browser involved without sending your private scene."]
  ]},
  {path:"/privacy",title:"Privacy policy",lead:"Your scripts and recordings belong to a temporary tab session. Signing in does not save a project.",sections:[
    ["Your session","The browser-only preview keeps your writing in the tab. With Studio enabled, the server temporarily holds scripts, cast, direction, job state and recordings. The project and voice services hold this work in memory for the session. Rendering and delivery can also use temporary files. Keep your own copies of the text and finished audio, even when you are signed in."],
    ["Google sign-in","Google handles your Google password. Samvaad checks your Google account ID and verified email, including any domain information needed to determine your allowance. We use a keyed hash of the ID to recognise your account and an encrypted session cookie to display your email. We do not keep Google access tokens."],
    ["Email and password","Where available, Samvaad stores your email address, optional name and a salted Argon2id password hash. You need to verify your email before signing in. Google and password sign-ins stay separate even when they share a word balance."],
    ["Verification and recovery","Brevo processes your address and the email containing your single-use link and code for delivery. Samvaad stores a hash of the code. Verification links and codes expire after 24 hours and reset links and codes after 30 minutes. Expired pending registrations are removed during cleanup. Keep codes private."],
    ["Cookies and limits","Secure, essential cookies identify a guest browser for up to 30 days and a signed-in session for up to 24 hours. We keep hashed session identifiers, usage totals and request identifiers in the hosted database. A keyed hash of your verified email helps enforce one lifetime allowance across sign-in methods. A protected network identifier helps limit abuse. We do not fingerprint your device."],
    ["Feedback","Your message, category and optional contact details are stored privately with a guest or account identifier. Database cleanup removes feedback once it is at least 30 days old. Contact details you type here are part of your submission even if you never sign in. Only the Samvaad team reviews feedback. Avoid including sensitive information."],
    ["What stays local","Typing, editing and reading TXT or Markdown files do not send those files to Sarvam. Recording a voice note uses the microphone after browser permission. You can listen before choosing transcription. A local file can become part of a later request if you use its text to generate speech or ask for a translation."],
    ["What goes to Sarvam","AI drafting, direction, language processing, synthesis, translation and review can send the relevant text, speaker context and directions. Document extraction sends the PDF. Transcription and verification send audio. When you approve a dub, Samvaad sends only the selected WAV audio, languages and speaker count to Sarvam to translate the dialogue and clone the synthetic voices. Only use voices you have permission to use. Sarvam AI processes submitted content under its own terms. Ending a Samvaad session cannot recall a request that has reached Sarvam. Avoid confidential or sensitive material."],
    ["Retention and cancellation","Studio projects expire after two hours and can disappear sooner if the server restarts. Reloading starts a fresh project session. Usage records persist to enforce free limits. Cancelling stops further work where possible, but processing that already started may finish."],
    ["Your choices","Use Data deletion to end the session early. Downloads and files shared with other apps remain under your control. External links open services with their own privacy policies. Never submit private content in a public issue."]
  ]},
  {path:"/terms",title:"Terms of use",lead:"Use Samvaad responsibly and review synthetic audio before you publish or share it.",sections:[
    ["Permission to use content","Only upload or record material you are entitled to process. Get permission for other people’s personal information and recordings. Make sure you can send the material to external AI services before using those tools. For example, a document may include a private note or a recorded conversation may include a second speaker. Check the whole file before submitting it for extraction or transcription."],
    ["Responsible use","Do not impersonate others deceptively, mislead listeners, harass people or distribute unlawful material. Respect privacy, copyright and applicable disclosure requirements for synthetic media. When you share a fictional exchange, consider whether a listener could mistake it for an authentic recording of a real person."],
    ["Check your results","AI output can omit words, change meaning or mispronounce a name. You are responsible for reviewing your script, translations and audio and confirming you have the rights needed for your intended use. Compare names, dates and quantities with your source, especially after translation. Listen through the exported file to catch missing lines or overlapping speech."],
    ["Free use and availability","Guest and account word allowances are limited. They do not renew automatically. Do not create additional identities to bypass limits or disrupt other sessions. AI tools may become unavailable even if you have words left. Keep copies of your work. A remaining word balance does not extend the life of a temporary project or restore one after a reload."],
    ["Questions","Email us about your account or use GitHub issues for general questions. Never send passwords or verification codes. Use a fictional example in public reports and keep private information out of screenshots."]
  ]},
  {path:"/data-deletion",title:"Data deletion",lead:"End this temporary session and discard its scripts, cast and generated takes.",sections:[
    ["Before deleting","Download finished audio and copy any script you want to keep. Deleting a session cannot be undone. Work in another tab belongs to a separate session. If you have several tabs open, return to the composer to check which script is in this one before you confirm."],
    ["Delete now","Choose Delete now below and confirm to discard this tab’s scripts, takes and pending work. The studio requests cleanup and reloads after a successful response. If the request fails, try again. A request already sent to Sarvam may still finish. This action leaves your sign-in and allowance unchanged."],
    ["Delete your account","If you are signed in, open Account in the composer and choose Delete account. A successful request removes that account’s Samvaad sessions, email credentials, recovery codes and linked feedback. It does not delete your Google account or a separate Samvaad sign-in. A pseudonymous usage record remains to enforce the lifetime allowance. Guest feedback is separate and is removed by the 30-day cleanup process. Clear the studio session too if you use a shared device."],
    ["If you close the tab","The browser requests cleanup when you leave, but delivery can fail. Sessions expire after two hours and the server checks for expired data every 30 seconds. A forced shutdown can leave temporary render files."],
    ["What remains","Deleting a studio session does not delete downloaded files, shared copies, earlier local studio data, request timestamps or content already submitted to another service. Manage local copies on your device and contact the relevant service about its retention policy."]
  ]},
  {path:"/releases",title:"Release history",lead:"How Samvaad grew from a script reader into a multilingual audio studio.",sections:[
    [version+"   Automatic production","Choose an output format at the composer and generate a complete story. Open the studio to adjust individual lines or prepare missing audio with Play story. File import now includes drag and drop and an editable preview. Dedicated help pages and browser history keep navigation in one session. The studio also interprets natural delivery cues such as “[Whispers]” before preparing speech."],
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
        {["/privacy","/terms"].includes(path) && <a href="mailto:connectwithsamvaad@gmail.com">connectwithsamvaad@gmail.com <ArrowUpRight/></a>}
        {["/about","/terms"].includes(path) && <a href="https://github.com/Abhijeet11a/Samvaad/issues" target="_blank" rel="noreferrer">Contact via GitHub <ArrowUpRight/></a>}
        <a href="/" onClick={route}><ArrowLeft/>Return to composer</a>
      </article>
    </main>
  </div>
}
