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

## Stage 3 · 26 December 2026 IST

The editor now includes per-character waveform lanes, playback and seeking, clip ordering, pauses and overlaps, levels, fades and cancellable FFmpeg exports. Theme and mix changes persist in browser storage. Translated projects preserve cast IDs and ordering while keeping their own take history.

Five live submissions used synthetic material through the gateway. Prism returned three decision scores. Dictate returned 36 characters of finished text from WebM. Translate returned one English-to-Hindi line. Saaras returned seven word times and no normalized word differences. Document AI completed a one-page generated PDF and extracted 24 characters. The PDF check used typeset text. Scan quality, handwriting and physical microphone capture were not evaluated. These checks used fixture project and recording lookups. The earlier 105B and speech generation checks were not repeated.

Local verification passed 65 Python and 13 frontend tests plus the production build. Chrome used the standard launcher, a cached bilingual four-clip project, simulated microphone input and mocked provider previews. Checks covered project reload, waveform navigation, pause, mix changes and both downloads. Chrome decoded both exports at 8.37 seconds. No document overflow appeared at 320, 390, 820 or 1440 pixels. A separate test rendered a completed take with real FFmpeg during simulated regeneration. Cancellation was tested with a controlled slow render.

## Stage 4 · v0.4.0 · 26 December 2026 IST

The studio opens on a blank composer. Writers can review a draft from a brief, bring their own script or try the sample. The editor adds mobile drawers, a collapsible inspector and timeline, session deletion and optional native file sharing. Theme and mix settings now last only for the current page. Separate temporary stores replace access to persistent projects and takes.

Chrome ran the standard launcher with synthetic speech and provider fixtures. Checks covered draft editing, PDF and simulated microphone previews, local analysis, cast changes, translation, review, take generation, pinning, regeneration, verification, playback, waveform controls, deletion, reload and a new tab. Dark and light layouts were inspected. Document width matched 320, 390, 820, 1091 and 1440 pixel viewports.

Two independent Chrome contexts each generated twelve three-second clips and started real FFmpeg exports within 2 ms of each other. Chrome decoded the WAV and MP3 to 36 seconds with distinct expected test tones. During the repeat run a third context edited a title in 41 ms and finished saving and opening Direction within 202 ms. Both export responses arrived after one second. Chrome reported no long tasks during the repeat interaction, following a 52 ms task in the first run. Cancelling one render returned 409 while the other finished and decoded correctly. Automated tests also deny foreign project, audio, export and cancellation requests.

These are local observations with synthetic material. Provider quality, physical microphone recording, native share targets and sustained load on other devices remain unverified. No live credits were used for Stage 4.

## 26 December 2026 · v0.4.1

The composer now takes a script to a downloadable story. Choose WAV or MP3, then generate. The studio remains available for per-line direction, voice comparisons and timeline changes. Browser navigation keeps the active session in memory. Nine guide and release pages replace footer summaries.

Live checks on fictional material used contextual analysis, drafting, speech synthesis, Language Identification, Transliteration, Translate, Document AI, Dictate, Prism and Saaras. A three-line English and Hinglish story preserved the original script, skipped an unquoted delivery cue and normalized a Roman Hindi phrase while retaining the English words and hesitation. Chrome played the mix, paused and resumed. Changing one emotion produced one new recording. Play story prepared only the other missing line. Selected-line and two-line translation previews left the source intact.

The narrator’s opening “The” was audible in the new WAV. The first half-second correlated at 1.00000 with the resampled take and 0.99986 after a local MP3 encode and decode. These checks cannot establish what happened on the original playback device. Both preview paths now wait for audio context startup and schedule from sample zero on replay.

With synthetic voices and two real FFmpeg exports in progress, a third Chrome session edited in 49 ms and saved in 320 ms in one run. All nine guide routes and Back passed at widths of 390, 768 and 1360 pixels. Local checks passed 85 Python tests and 16 frontend tests, plus the web build. Physical microphone capture, handwriting accuracy, every language and every device remain unverified.
