# Samvaad · संवाद

**Every character deserves a voice.**

Samvaad is a script-first voice production studio for storytellers, audiobook creators and audio drama teams. It turns written narration and dialogue into an expressive, editable performance while keeping the author's words intact. Creators can cast recurring characters, direct individual lines, compare takes and regenerate one line without rebuilding the story.

## What works today

- Paste a script or import UTF-8 TXT and Markdown files. Local parsing identifies narration and speakers, and flags ambiguous attribution for review.
- Use Sarvam 105B for contextual character analysis and performance suggestions. The original script remains the source of the spoken words.
- Save projects with persistent character IDs, voice assignments and line settings. Add or remove characters as the cast changes.
- Choose a language per line while keeping a character's assigned voice. Hindi and English have been tested with live speech.
- Adjust supported emotion, vocal sound, pace, pitch and loudness controls. Audition voices and generate independent takes with Sarvam's latest TTS model.
- Compare takes, select the preferred recording, regenerate selected lines and play the full story in order.

- Preview text from a PDF or a short voice note. Edit the result before starting a new script.
- Translate a line or the whole story into a separate project. Review speaker, intent and emotion suggestions without changing direction.
- Check a selected take against its words, inspect reported timings and pin a preferred take before regenerating.
- Arrange character tracks on a waveform timeline. Seek, reorder clips, adjust gaps or overlaps, set levels and fades, then export WAV or MP3 locally.

## Produce a story

1. Open **Import or dictate** or paste a script. Analyze it and save a project. Assign a speaker and language to each line.
2. Generate the missing takes. Audition alternatives in Direction. **Pin current take** and save to keep a default reading during regeneration. Otherwise the newest compatible recording is used.
3. Click a waveform to seek. Use **Earlier** and **Later** to arrange clips. Negative gaps overlap the preceding clip. Lower the volume if the overlap warning appears.
4. When every block has audio, choose a format and **Export mix**. Download the result before leaving the project. The export uses the mix at the time you started it.

## Sarvam tools

| Product | Studio use |
| --- | --- |
| Sarvam 105B | Suggest speakers and delivery from script context |
| Sarvam’s latest TTS model | Generate expressive takes and auditions |
| [Saaras](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/rest-api) | Compare a take of up to 30 seconds with its script. Confidence refers to language detection. Recognition differences need listening review. |
| [Translate](https://docs.sarvam.ai/api/api-guides-tutorials/models/sarvam-translate) | Preview up to 2,000 characters per line, using one request per line changing language |
| [Document AI](https://docs.sarvam.ai/doc-ai/parse/response-format) | Extract reading-order text from a PDF up to 4 MB, including scans |
| [Dictate](https://docs.sarvam.ai/api/api-guides-tutorials/dictate/overview) | Record locally for up to 25 seconds and listen before sending a note for cleaned-up text |
| [Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism) | Estimate whether a dialogue choice needs manual review using the line and its neighbors |

## How it is built

The React and TypeScript studio calls a FastAPI gateway. Separate services handle project storage, script direction and voice synthesis. Projects and audio jobs persist locally. Two bounded voice workers process requests in the background with caching, cancellation and a local request allowance. A completed take stays attached to its source line, so changes to another line do not require regenerating it.

The timeline uses Web Audio for preview and local FFmpeg for rendering. Mix settings and theme preferences stay in this browser. Script, cast and preferred takes live in the local project store.

## Quickstart

Requirements are Python 3.11, Node.js 24 and pnpm 11.25.0. From the repository root, create a Python virtual environment, install `requirements.txt`, run `pnpm --dir apps/web install --frozen-lockfile`, then start `studio.py` with the virtual environment's Python. Open `http://127.0.0.1:5173` to try local script analysis. Live Sarvam features require your own authorized access and server-side environment configuration.

Run `python -m pytest`, `pnpm --dir apps/web test` and `pnpm --dir apps/web build` to verify the checkout. [Development progress](docs/progress.md) records completed checks and limitations. [GitHub Actions](https://github.com/Abhijeet11a/Samvaad/actions) runs the automated checks on each push.

## Current limits

Samvaad is a local, single-user preview. The eleven documented language options are available, with live quality checks completed for Hindi and English. Export runs one job at a time, up to 500 clips, 200 MB of input and one hour of output. The mix is 24 kHz mono, with 16-bit PCM WAV or 128 kbps MP3. Long sessions need sufficient browser memory. Cancellation cannot reverse a provider request already in progress. The local counter tracks attempts. Actual cost can depend on duration, text length or page count. Only send material you are authorized to share with Sarvam.

Built with AI-assisted development using Codex.
