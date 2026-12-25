# Progress · 25 December 2026 IST

Implemented a local studio for TXT and Markdown scripts, a gateway with an attempt cap, and a director that preserves original Hindi and English text. Unattributed dialogue is flagged for review. The browser displays cast members and plays two separate synthetic samples.

Live checks used three requests. Sarvam 105B returned the narrator, Aanya and Kabir and one narration note. The two dialogue directions were empty. Sarvam's latest TTS model read the same original line with the same voice twice. The WAVs lasted 2.00 and 2.16 seconds. The difference sounded subtle. Chrome played both to completion. Exact credit debits were not measured.

30 Python tests and three frontend tests passed locally. The web build passed. Chrome showed no horizontal overflow at 390, 768 and 1366 pixels. A mixed-language Markdown import produced two named characters and one unresolved speaker. Independent review led to regression tests for partial name matches, adjacent dialogue cues and safe provider errors.

The preview is single-user and local. Scripts are held in memory. The speech samples are independent of the editor selection. Project persistence, per-line generation and timeline editing remain future work.

## Stage 2 · 25 December 2026 IST

Saved projects now retain stable cast IDs, voice assignments, editable delivery and preferred takes. The catalogue contains 222 voice/style combinations, with reuse warnings based on the speaker portion of the ID. This count does not represent distinct speakers. Eleven language options are available. The live trial covered Hindi and English only.

A project service stores versioned scripts and cast records. The gateway rejects stale generation requests. The voice service runs two workers with durable jobs, cancellation, a single bounded rate-limit retry and a 512 MiB audio ceiling. Queued work resumes on restart. Interrupted running jobs fail safely to avoid replaying an uncertain charge.

The local Chrome trial used the standard launcher. A four-block bilingual scene received four contextual notes from 105B. The narrator and two characters used three personas. One character kept her persona across Hindi and English. Audition, independent regeneration, preferred-take selection and full playback succeeded. The previous takes remained unchanged. A cache hit reused the saved recording after restart.

Seven additional live requests were metered, including one analysis, one audition, four initial takes and one regeneration. No remaining balance was inferred. The local preview requires a trusted single-user workstation. Real cancellation during billing and quality in the other nine languages remain unverified.

Local checks passed on 47 Python and nine frontend tests. Browser widths of 390, 820 and 1440 pixels showed no document overflow. No public deployment, timeline, speech verification or export is included.
