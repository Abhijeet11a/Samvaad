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

## How it is built

The React and TypeScript studio calls a FastAPI gateway. Separate services handle project storage, script direction and voice synthesis. Projects and audio jobs persist locally. Two bounded voice workers process requests in the background with caching, cancellation and a local request allowance. A completed take stays attached to its source line, so changes to another line do not require regenerating it.

The two live Sarvam integrations are **Sarvam 105B** for script direction and **Sarvam's latest TTS model** for expressive speech. Automated tests use controlled provider responses. A live Hindi and English story test covered character casting, language switching, take comparison, selective regeneration and browser playback.

## Quickstart

Requirements are Python 3.11, Node.js 24 and pnpm 11.25.0. From the repository root, create a Python virtual environment, install `requirements.txt`, run `pnpm --dir apps/web install --frozen-lockfile`, then start `studio.py` with the virtual environment's Python. Open `http://127.0.0.1:5173` to try local script analysis. Live Sarvam features require your own authorized access and server-side environment configuration.

Run `python -m pytest`, `pnpm --dir apps/web test` and `pnpm --dir apps/web build` to verify the checkout. [Development progress](docs/progress.md) records completed checks and limitations. [GitHub Actions](https://github.com/Abhijeet11a/Samvaad/actions) runs the automated checks on each push.

## Current limits

Samvaad is a local, single-user preview. The eleven documented language options are available, with live quality checks completed for Hindi and English. Speech verification, a waveform timeline, final audio export and public deployment are planned. Cancellation cannot reverse a provider request already in progress. The local request counter measures attempts rather than billed credits.

Built with AI-assisted development using Codex.
