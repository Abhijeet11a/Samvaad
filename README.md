# Samvaad · संवाद

**Every character deserves a voice.**

Samvaad is a script-first voice production studio for storytellers, audiobook creators and audio drama teams. It turns written narration and dialogue into an expressive, editable performance while keeping the author's words intact. Creators can cast recurring characters, direct individual lines, compare takes and regenerate one line without rebuilding the story.

## What works today

- Start with an idea, genre, cast and direction or paste an existing script. Edit a Sarvam 105B draft before using it. Import UTF-8 TXT and Markdown locally.
- Use Sarvam 105B for contextual character analysis and performance suggestions. The original script remains the source of the spoken words.
- Keep character IDs, voice assignments and line settings stable across edits in the current session. Add or remove characters as the cast changes.
- Choose a language per line while keeping a character's assigned voice. Hindi and English have been tested with live speech.
- Adjust supported emotion, vocal sound, pace, pitch and loudness controls. Audition voices and generate independent takes with Sarvam's latest TTS model.
- Compare takes, select the preferred recording, regenerate selected lines and play the full story in order.
- Preview text from a PDF or a short voice note. Edit the result before starting a new script.
- Translate a line or the whole story into a separate project. Review speaker, intent and emotion suggestions without changing direction.
- Check a selected take against its words, inspect reported timings and confirm a preferred reading.
- Arrange character tracks on a waveform timeline. Seek, reorder clips, adjust gaps or overlaps, set levels and fades, then export WAV or MP3 locally.

## Produce a story

1. Paste a script, import a file, dictate, draft from an idea or try the sample. Put speakers on separate lines with a name and colon. Keep spoken hesitations in the dialogue. Write performance cues such as `[Softly]` outside quotes.
2. Choose **MP3** or **WAV** and **Generate audio**. This requests external AI processing. The director suggests voices and delivery, then Samvaad renders the lines and mixes them locally. Listen and download before leaving. Retry unfinished lines if needed.
3. **Edit in studio** opens the optional editor. Local analysis is available without live generation. Save voice or direction changes, then **Play story** to prepare changed lines and listen. Compare versions under Direction. Confirm and save a reading to keep it in the mix.
4. Expand **Timeline** to seek, reorder clips or adjust levels, fades and gaps. Negative gaps overlap clips. **Export mix** renders a snapshot while you edit. **Share** uses the system picker where file sharing is supported.

Mixed-language detection combines script heuristics and optional language assistance. Roman Hindi spans are chosen conservatively. Names, accents, timing and emotional interpretation still need listening review. The original script stays editable. Stage directions shape supported controls, and free-form notes are for review.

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

The React and TypeScript studio calls a FastAPI gateway. Separate services handle project storage, script direction and voice synthesis. Two voice workers rotate between sessions. Web Audio handles playback and two background render slots run local FFmpeg. A completed take stays attached to its source line, so changing another line does not require regenerating it. See [component sources and licenses](docs/components.md).

## Temporary sessions

Every reload or new tab starts fresh. No sign-in, cookies or saved browser preferences are required. The tab holds a random capability in memory. Project and voice services use separate in-memory SQLite databases for each session. Earlier private project databases and recordings stay untouched and inaccessible through this interface.

Copy your text and download audio before leaving. **Delete session** revokes access and requests immediate cleanup. Closing a tab makes a best-effort discard request. Access expires after two hours, with cleanup checks every 30 seconds. FFmpeg uses temporary files during rendering and delivery. A forced shutdown can leave files in the system temporary directory. The local request ledger retains attempt times.

AI actions send the relevant text, documents or audio to Sarvam. Its retention terms apply independently. Deletion cannot recall submitted requests or shared files. Only use material you are authorized to share.

## Quickstart

Requirements are Python 3.11, Node.js 24 and pnpm 11.25.0. From the repository root, create a Python virtual environment, install `requirements.txt`, run `pnpm --dir apps/web install --frozen-lockfile`, then start `studio.py` with the virtual environment's Python. Open `http://127.0.0.1:5173` to try local script analysis. Live Sarvam features require your own authorized access and server-side environment configuration.

Run `python -m pytest`, `pnpm --dir apps/web test` and `pnpm --dir apps/web build` to verify the checkout. [Development progress](docs/progress.md) records completed checks and limitations. [GitHub Actions](https://github.com/Abhijeet11a/Samvaad/actions) runs the automated checks on each push.

## Current limits

This free preview runs on a trusted loopback workstation. Keep it off public networks. Preview access depends on available resources. Live speech has been checked in Hindi and English among eleven language options. The local allowance counts attempts across sessions. Provider charges can depend on duration, text length or page count, including requests already sent when you cancel.

- Up to 16 sessions, 12 projects per session, 10,000 characters and 500 blocks per script.
- Up to 16 pending voice jobs and 128 MiB of take audio per session, 32 pending jobs and 512 MiB overall.
- One export per session, eight total including queued jobs. Each mix supports up to 500 clips, 200 MB of input and one hour of output. Output is 24 kHz mono, 16-bit PCM WAV or 128 kbps MP3. Large mixes require sufficient browser memory.

## Hosting

[Public read-only preview](https://abhijeet11a.github.io/Samvaad/) serves only the sample page from the gh-pages branch. The explicit Docker target `preview` serves the same file on port 8080. It has no API proxy and requires no secrets.

For Render select Web Service, Docker, main, Free, repository root, Dockerfile path `./Dockerfile`, build context `.`, health check `/healthz` and manual deployment. Leave Docker Command, pre-deploy command and secrets empty. The final `production` target runs `python -m services.hosted` on Render's PORT (default 10000). One non-root worker serves the compiled app and assets. The app supports in-browser text and sample inspection only. Health returns `{"status":"ok","live":false}`. All /api requests are denied and private service modules stay dormant. No environment switch unlocks them.

The private integration target (`docker build --target studio -t samvaad-studio .`) packages the compiled web app and existing Python services for integration testing. Its default command binds only the gateway to loopback. It does not launch a public studio. Keep the local launcher on loopback.

Before enabling generation on a host, configure a verified login and callback on the final HTTPS origin, enforce session ownership and rate limits before every API request, and reserve per-account and global spend atomically in a durable store across restarts. Verify prepaid-only funding and denial at exhaustion before providing private provider configuration. The local request counter is insufficient on ephemeral hosting.
