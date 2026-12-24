# Progress · 25 December 2026 IST

Implemented a local studio for TXT and Markdown scripts, a gateway with an attempt cap, and a director that preserves original Hindi and English text. Unattributed dialogue is flagged for review. The browser displays cast members and plays two separate synthetic samples.

Live checks used three requests. Sarvam 105B returned the narrator, Aanya and Kabir and one narration note. The two dialogue directions were empty. Sarvam's latest TTS model read the same original line with the same voice twice. The WAVs lasted 2.00 and 2.16 seconds. The difference sounded subtle. Chrome played both to completion. Exact credit debits were not measured.

30 Python tests and three frontend tests passed locally. The web build passed. Chrome showed no horizontal overflow at 390, 768 and 1366 pixels. A mixed-language Markdown import produced two named characters and one unresolved speaker. Independent review led to regression tests for partial name matches, adjacent dialogue cues and safe provider errors.

The preview is single-user and local. Scripts are held in memory. The speech samples are independent of the editor selection. Project persistence, per-line generation and timeline editing remain future work.
