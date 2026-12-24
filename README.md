# Samvaad · संवाद

Every character deserves a voice.

A local, script-first voice studio for Hindi and English. Open the sample, select a character to jump to their first line, or choose **Edit** and analyze your own script. TXT and Markdown imports use UTF-8. You can try local analysis without a provider account.

## Run locally

Use Python 3.11, Node 24 and pnpm 11.25.0. In PowerShell, from the repository root:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
pnpm --dir apps/web install --frozen-lockfile
.venv\Scripts\python studio.py
```

On macOS or Linux use `python3.11` and `.venv/bin/python`. Open http://127.0.0.1:5173 and use Ctrl+C to stop. The editor holds unsaved changes in memory. Keep your original script.

## How it works

The browser calls a loopback FastAPI gateway on port 8000 through Vite. The gateway calls an independently running director on 8001. The director splits source text into ordered blocks using labels, screenplay cues and quoted speech. It flags unresolved speakers. Complex prose and unconventional formatting can require manual corrections.

`POST /api/analyze` accepts `text` (up to 10,000 Unicode code points) and `mode` (local or sarvam). Each returned block contains text, kind, nullable speaker and nullable direction. Joining block text must reconstruct the input exactly. Sarvam 105B annotates existing blocks by index and receives at most 40 blocks. The gateway and browser reject source changes.

## Optional provider checks

Use a trusted, single-user machine only. Do not expose development ports. Local processes can access the preview. Check your credit balance before enabling live requests.

Copy .env.example to .env only if .env does not already exist. Set the API key locally and choose a cumulative attempt limit from 1 to 12. Zero disables live calls. Restart the launcher. Only explicitly selected Sarvam analysis sends your script to the provider. Use content you have permission to process.

For approved speech access, install the SDK version specified by your provider and configure its model and speaker locally. Run `python -m services.voice.smoke` in the virtual environment. This separate command requests two synthetic readings of one original line, validates WAV data and skips existing samples. Choose **Refresh samples** to listen. No public synthesis endpoint is exposed.

The shared local attempt counter in .private/usage.sqlite includes failures and requests rejected downstream. It does not measure billed credits. Set the limit back to zero after testing. Never commit .env, private guides, audio, or credentials.

## Verify

Run `python -m pytest` in the virtual environment, then `pnpm --dir apps/web test` and `pnpm --dir apps/web build`. CI uses simulated provider responses. Live provider results require separate verification.

This prototype does not yet save projects, synthesize a full cast, verify speech or export a mix. Built with AI-assisted development using Codex.
