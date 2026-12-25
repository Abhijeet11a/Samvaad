# Samvaad · संवाद

Every character deserves a voice.

A local multilingual script and voice studio. Import UTF-8 TXT or Markdown, or try the sample without an account. Analyze the script and choose **Save project**. Then assign voices, adjust delivery per line and select takes for **Play story**.

## Run locally

Use Python 3.11, Node 24 and pnpm 11.25.0. From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
pnpm --dir apps/web install --frozen-lockfile
.venv\Scripts\python studio.py
```

On macOS or Linux use `python3.11` and `.venv/bin/python`. Open http://127.0.0.1:5173 and use Ctrl+C to stop. The launcher starts Vite, a FastAPI gateway, a script director, a project store and one voice service with two workers. Keep ports 5173 and 8000–8003 local to a trusted single-user machine.

## Optional live analysis and speech

1. Copy .env.example to .env only if the latter is absent. Configure the API key locally. For authorized speech access, install the exact SDK version supplied by your provider in the virtual environment and configure the model. The speaker setting is only needed for the optional standalone smoke check.
2. Check credits. Set SAMVAAD_LIVE_REQUESTS to a cumulative attempt limit from 1 to 33, then restart. Zero disables spending. The shared ledger in .private/usage.sqlite counts attempts including failed requests, segments and retries. It does not measure billed credits.
3. Choose Sarvam 105B to send a script for contextual suggestions. Local analysis stays offline. Review speaker assignments, language and emotion before generation. Hindi and English have been exercised with live speech. Other language choices require manual review.
4. Save changes before auditions or generation. Requests for long lines may use multiple segments. Cancellation discards late results but cannot reverse an in-flight charge. Reset the limit to zero and restart after testing.

Scripts support 10,000 characters and up to 40 blocks for live analysis. Use content you have permission to process. Saved projects, synthetic takes and usage records stay in .private/. Keep that directory and .env out of Git. Back up local data before moving the checkout.

## Verify

Run `python -m pytest` in the virtual environment, then `pnpm --dir apps/web test` and `pnpm --dir apps/web build`. CI uses simulated provider responses. See [progress](docs/progress.md) for live checks and limitations.

Built with AI-assisted development using Codex.
