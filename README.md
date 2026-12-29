# Samvaad | Voice studio for spoken stories

Samvaad is a script-first voice production studio for storytellers, audiobook creators and audio drama teams. It turns written narration and dialogue into an expressive, editable performance while keeping the author's words intact. Creators can cast recurring characters, direct individual lines, compare takes and regenerate one line without rebuilding the story.

A narrator might need a quieter reading, while two characters need distinct voices and a shorter pause between replies. Samvaad keeps those choices attached to individual lines. A director can keep a good performance, change the timing around it and record just the reply that needs another take.

## A first session for reviewers

[Open Samvaad](https://samvaad-a87k.onrender.com) · [Watch the demo](https://samvaad-a87k.onrender.com/assets/samvaad-demo.mp4) · [Run locally](#quickstart)

The free hosted service can take about a minute to wake after inactivity. If the first page returns 502, wait a minute and reload once. If it persists, use the local setup. Choose **Watch Demo** on the landing page to play the film in the studio.

Choose **Try a sample** or paste these four lines under **Use an existing script**.

```text
Narrator: The platform clock stopped at six.
Mira: [Softly] Main office ja rahi hoon, Dev.
Dev: Wait, tum kahan ho?
Mira: I'm at the station.
```

1. Choose **Edit in studio** for a first pass without live generation. Look for three cast entries, four lines and the same Mira on both turns. The name at the end of Mira’s first sentence belongs to the dialogue.
2. Inspect the text, cue and voice for each line. Change one assignment and check the other turns for that character. Save your changes before leaving the editor.
3. For a rendered example, choose **WAV** and **Generate audio** from the composer. This sends the script to Sarvam and uses your allowance. Local generation requires provider access. The status identifies the current step. A moving bar means the duration is unknown. Counts show completed units where the studio can measure them.
4. Listen for three things in the result. Does the narrator sound distinct? Does the English word “office” stay natural in the Hindi sentence? Is there enough space before Dev replies? Retake a line for delivery and check the spacing between replies.
5. Download WAV for further editing or MP3 for a smaller listening copy. Play the downloaded file before closing the session.

### Dub an exported story

In the hosted studio, choose **Dub WAV** beside a finished WAV. For a mix longer than 30 seconds, select and preview a clip of 1–30 seconds. Shorter eligible mixes use the full recording. Set the source and target languages and the speaker count. Confirm you have the necessary voice rights and consent to cloning before choosing **Upload & dub**. Each accepted job uses one dub. The separate dubbing allowance resets on the first of the month (IST).

Keep the tab open. You can close the dialog and reopen it to check progress. When the dub finishes, download WAV or MP3. Listen for speaker changes, pronunciation and timing against the original.

## Studio capabilities

- Start with an idea, genre, cast and direction or paste an existing script. Edit a Sarvam 105B draft before using it. Import UTF-8 TXT and Markdown locally.
- Use Sarvam 105B for contextual character analysis and performance suggestions. The original script remains the source of the spoken words.
- Keep character IDs, voice assignments and line settings stable across edits in the current session. Add or remove characters as the cast changes.
- Keep a character’s voice across languages. Try an English reply followed by a Hindi line, then review the language and emotion under **Direction**. Check names and mixed-language phrases by ear.
- Adjust supported emotion, vocal sound, pace, pitch and loudness controls. Audition voices and generate independent takes with Sarvam's latest TTS model.
- Compare takes, select the preferred recording, regenerate selected lines and play the full story in order.
- Preview text from a PDF or a short voice note. Edit the result before starting a new script.
- Translate a line or the whole story into a separate project. Review speaker, intent and emotion suggestions without changing direction.
- Check a selected take against its words, inspect reported timings and confirm a preferred reading.
- Arrange character tracks on a waveform timeline. Seek, reorder clips, adjust gaps or overlaps, set levels and fades, then export WAV or MP3.

## Produce a story

1. Paste a script, import a file, dictate, draft from an idea or try the sample. Put speakers on separate lines with a name and colon. Keep spoken hesitations in the dialogue. Write performance cues such as `[Softly]` outside quotes.
2. Choose **MP3** or **WAV** and **Generate audio**. This requests external AI processing. The director suggests voices and delivery, then Samvaad renders the lines and mixes them on the studio server. Listen and download before leaving. Retry unfinished lines if needed.
3. **Edit in studio** opens the optional editor. Local analysis is available without live generation. Save voice or direction changes, then **Play story** to prepare changed lines and listen. Compare versions under Direction. Confirm and save a reading to keep it in the mix.
4. Expand **Timeline** to seek, reorder clips or adjust levels, fades and gaps. Negative gaps overlap clips. **Export mix** renders a snapshot while you edit. **Share** uses the system picker where file sharing is supported.

Mixed-language detection combines script heuristics and optional language assistance. Roman Hindi spans are chosen conservatively. Names, accents, timing and emotional interpretation still need listening review. The original script stays editable. Stage directions shape supported controls, and free-form notes are for review.

### Writing dialogue that survives a second draft

Use a consistent label for each person. For unnamed voices, try `Guard 1:` and `Guard 2:`. Give the narrator a separate line. In prose, put dialogue in quotation marks and include a nearby attribution. Check the cast when a scene contains several possible speakers. A missing label is a prompt for editorial judgment.

For Hinglish, keep the spelling you want to edit. Assisted analysis selects Roman Hindi phrases from the original line. The speech preparation step checks the selection, protects cast names and converts recognized words for Hindi synthesis. For example, the intended reading of `Main office ja rahi hoon` is `मैं office जा रही हूँ`. The editor keeps the Roman version. Unknown spellings can pass through unchanged. Always listen back to names and words shared across languages.

## Sarvam tools

| Product | Studio use |
| --- | --- |
| Sarvam 105B | Draft a script from a brief or suggest speakers and delivery from script context |
| Sarvam’s latest TTS model | Generate expressive takes and auditions |
| [Saaras](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api) | Compare a take of up to 30 seconds with its script. Confidence refers to language detection. Recognition differences need listening review. |
| [Translate](https://docs.sarvam.ai/api/api-guides-tutorials/models/sarvam-translate) | Preview up to 2,000 characters per line |
| [Document AI](https://docs.sarvam.ai/doc-ai/parse/response-format) | Extract reading-order text from a PDF up to 4 MB, including scans |
| [Dictate](https://docs.sarvam.ai/api/api-guides-tutorials/dictate/overview) | Record locally for up to three minutes including pauses (up to seven requests) and listen before sending a note for cleaned-up text |
| [Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism) | Estimate whether a dialogue choice needs manual review using the line and its neighbors |
| [Language Identification](https://docs.sarvam.ai/api-reference/text/identify-language) | Check language and script for ambiguous passages during assisted direction |
| [Transliteration](https://docs.sarvam.ai/api-reference/text/transliterate-text) | Render selected Roman Hindi words in Devanagari for speech while retaining English spans |

## How it is built

```mermaid
flowchart TD
    A[Composer and studio] --> B[FastAPI gateway]
    B --> C[Script director]
    B --> D[Temporary project store]
    B --> E[Voice queue]
    B --> F[FFmpeg mix and export]
    C --> G[Sarvam analysis]
    B --> H[Sarvam language and import tools]
    E --> I[Sarvam speech synthesis]
    B --> J[Hosted identity and allowances]
    J --> K[(PostgreSQL)]
    F --> L[WAV or MP3 download]
```

| Area | Implementation | Responsibility |
| --- | --- | --- |
| Browser | React, TypeScript, Vite, Web Audio | Script editing, cast controls, playback and timeline |
| Direction | Python, FastAPI, Pydantic | Parse the source, validate proposed labels and prepare spoken text |
| Projects | SQLite in memory | Associate speakers, revisions, takes and mix choices with one temporary session |
| Rendering | Python workers and FFmpeg | Prepare audio, combine selected clips and encode the download |
| Hosted accounts | Google OpenID Connect, verified email and PostgreSQL | Verify identity and enforce usage across sessions |


The React and TypeScript studio calls a FastAPI gateway. Separate services handle project storage, script direction and voice synthesis. Two voice workers rotate between sessions. Web Audio handles playback and FFmpeg renders on the studio server. A completed take stays attached to its source line, so changing another line does not require regenerating it. See [component sources and licenses](docs/components.md).

## Temporary sessions

Every reload starts a new temporary project. The loopback launcher requires no login. Configured hosted sessions use secure cookies and PostgreSQL for identity, quotas and private feedback. The tab holds a random capability in memory. Project and voice services use separate in-memory SQLite databases for each session. Earlier private project databases and recordings stay untouched and inaccessible through this interface.

Copy your text and download audio before leaving. **Delete session** revokes access and requests immediate cleanup. Closing a tab makes a best-effort discard request. Access expires after two hours, with cleanup checks every 30 seconds. FFmpeg uses temporary files during rendering and delivery. A forced shutdown can leave files in the system temporary directory. The local request ledger retains attempt times.

AI actions send the relevant text, documents or audio to Sarvam. Its retention terms apply independently. Deletion cannot recall submitted requests or shared files. Only use material you are authorized to share.

## Quickstart

Install Python 3.11, Node.js 24 and pnpm 11.25.0. Make sure **5173 and 8000–8003** are free. Run these commands from the repository root.

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS or Linux users can instead run source .venv/bin/activate
python -m pip install -r requirements.txt
pnpm --dir apps/web install --frozen-lockfile
python studio.py
```

Open **[http://127.0.0.1:5173](http://127.0.0.1:5173)**. Use this exact address because the gateway checks the browser origin. The single launcher starts the frontend and four local services. Leave the terminal open and press Ctrl+C to stop them.

No login or API key is needed to watch the demo or try local analysis. Paste the example above and choose **Edit in studio** to inspect the cast and lines.

### Enable Sarvam features locally

AI drafting and direction, voice generation, PDF extraction, dictation, translation and take verification require your own authorized Sarvam access. Stop the launcher first. If you do not have a root `.env`, copy the template once.

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```sh
# macOS or Linux
cp .env.example .env
```

Edit these entries in `.env`. Replace both placeholders with values authorized for your account.

```dotenv
SARVAM_API_KEY=<your-own-api-key>
SARVAM_TTS_MODEL=<your-authorized-compatible-tts-model>
SAMVAAD_LIVE_REQUESTS=10
```

The default `0` disables provider calls. Choose a lifetime limit of **1–150 requests** against the local request ledger. A single action can use several requests. Increasing the limit does not reset previous attempts.

Alternatively, `SAMVAAD_LIVE_REQUESTS=prepaid` removes the local ceiling and stops on a provider payment-required response. Use this only with prepaid-only billing confirmed on your account. Provider usage can cost money.

Restart with `python studio.py`. Keep `.env` private and never put credentials in frontend code. Google and email sign-in, account quotas and WAV dubbing are hosted-only features. The local launcher does not require a hosted database.

### Verification

Run `python -m pytest`, `pnpm --dir apps/web test` and `pnpm --dir apps/web build` to verify the checkout. [Development progress](docs/progress.md) records completed checks and limitations. [GitHub Actions](https://github.com/Abhijeet11a/Samvaad/actions) runs the automated checks on each push.

## Limits and recovery

- Scripts support up to 10,000 characters and 500 blocks. Split long work at scene boundaries. Recheck the cast after starting a separate session.
- Review extracted PDF text for page headers, reading order and speaker breaks. Dictation depends on browser microphone permissions. A transcript can miss pauses or change a name.
- If generation stops, inspect completed takes before retrying. A canceled request may already have reached the provider. Playback of existing audio is free.
- Output is mono at 24 kHz. WAV uses 16-bit PCM and MP3 uses 128 kbps. Large mixes require sufficient browser memory. Device sharing depends on browser support.
- Local tests use synthetic provider responses. Database integration tests require an isolated test database. Automated results cannot establish the quality of an accent or the naturalness of a performance.

## Accounts and privacy

Where enabled, guests receive 500 words. Signing in adds a separate lifetime allowance of 3,000 words for a standard account. The account panel shows the applicable balance. Shared service limits still apply. There is no checkout or automatic renewal.

Choose **Continue with Google** or create an email account and verify it using the message sent to your inbox. For an email account, choose **Forgot password?** on the login page. The reset link expires in 30 minutes. After resetting, log in again. Google-only users should use Google’s recovery flow.

Copy your script and download audio before switching accounts or signing out. Temporary studio work does not follow you between sessions. Account information and usage records are separate from temporary story audio. Only include contact details in feedback if you want to share them.

## Deployment notes

The workstation launcher is for loopback use. The static preview contains a sample only. The hosted build requires separate configuration for identity, storage and provider access. See the [hosted setup guide](docs/hosted.md) for deployment prerequisites. Keep credentials out of browser builds, screenshots, feedback and issue reports.
