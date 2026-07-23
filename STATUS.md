# TransferJay — Project Status (checkpoint 2026-07-21)

Platform for incoming JHU transfer students: predict which credits transfer
(direct / generic / petition-worthy / no credit), audit them against major+minor
requirements, and project a graduation date.

## What exists and works

- **`data/ground-truth-uci-jhu.json`** — the founder's real UCI→JHU outcome,
  de-identified, as labeled seed data (108 quarter units → 53.6 sem credits;
  four outcome buckets + model signals + the AP/cap strategy insight).
- **`data/requirements/`** — 128 files: JHU program requirements scraped from the
  e-catalogue (2026-27 edition). `ksas-degree-rules.json` holds degree-level rules
  (120 credits, 60-credit transfer residency + 4-semesters-in-residence, FA1–FA6,
  external-credit rules). Schema v1 (older files, alternatives in prose notes) and
  v2 (newer files: structured `slots`+`alternatives`, `pool_tag`, `catalog_year`).
- **`web/`** — working prototype (plain HTML/JS, no build step):
  plan picker (1–2 majors + 0–2 minors from `manifest.json`, 126 programs),
  sample-student loader (`sample-student.json` = founder's record), audit engine
  (slot matching incl. alternatives parsed from v1 notes, POS-tag pools,
  FA1 writing approximation), stat tiles (credits/residency/external-cap/projected
  graduation), petition what-if toggles with over-cap warning.
  **Verified in browser**: reproduces the founder's hand audit exactly
  (89.6/120, Spring 2027, cap 64.3/60 warning with all toggles on).
- Serve with: `python -m http.server 8377` in project root → http://localhost:8377/web/
  (`.claude/launch.json` config name: `transferjay`).

## DONE 2026-07-22: transcript ingestion + evaluation model

`server.py` (Flask, port 8377, launch.json now runs it; serves /web/ + /data/ too):
- `POST /api/parse-transcript` — pypdf extraction + line parser. Validated on the
  real UCI PDF: 32/32 courses, school + quarter-system + 7 AP exams detected.
- `POST /api/evaluate` — model v0 (grade rules → non-transferable list →
  ground-truth equivalency table → fuzzy title match vs 1091-course JHU index →
  lab/major-department heuristics). Blind accuracy (equivalency DB off): 13/32
  exact buckets, only 2 hard misses on credit-vs-no-credit (BME 3, INTL ST 1 —
  the genuinely surprising real rejections). DB on: matches reality.
- UI: upload PDF / manual entry → **editable review table** → evaluate →
  bucket table with reasons → "use in audit" (petition predictions become
  what-if toggles; incoming-student mode: 4-semester residency floor in the
  graduation estimate). Full flow verified in browser.
- **JHU internal transcripts** are auto-detected ("INTERNAL TRANSCRIPT" marker)
  and parsed by `parse_jhu_internal`: transfer-award block (17/17 awards, 53.6 cr
  exact) + JHU coursework (23/23 with grades/FA tags/terms; X grades = enrolled;
  registered rows show 0.0 credits → recovered from JHU course index, else 3.0
  estimate with a warning) → skips the model, goes straight to the audit.
  Inline status messages replace silent failures/alerts. Verified end-to-end in
  browser via simulated file attach.
- **Deployment prep (2026-07-22n)**: `requirements.txt`, `.gitignore` (excludes
  bank.db, bank/pdfs, admin-key — student data must never reach GitHub), 10 MB
  upload cap, and `DEPLOY.md` with click-by-click steps. Recommended host:
  PythonAnywhere free (persistent disk, HTTPS, $0) — SQLite+PDF persistence rules
  out serverless/ephemeral hosts; Render+disk (~$7/mo) as the nicer alternative.
  Git repo not yet initialized (user does that per DEPLOY.md).
- **Bank dashboard + network test-drive (2026-07-22m)**: `/bank` admin page
  (web/bank.html) — stats tiles, bucket totals, per-school table, submissions
  list with per-evaluation bucket breakdowns, one-click JSON export download.
  Bank READ endpoints now require the admin key (auto-generated at
  `data/admin-key.txt`, pass as ?key= or X-Admin-Key; no key → 403; submitting
  stays open). Server binds 0.0.0.0:8377 threaded, prints local + LAN URLs +
  bank URL at startup. Verified: 403 without key, dashboard renders with key,
  reachable via LAN IP. Windows Firewall prompt must be accepted by the user
  for other devices to connect (never change firewall settings for them).
- **Bank deduplication (2026-07-22l)**: `content_fingerprint()` = SHA-256 over
  canonical course content (school+system+sorted subject/number/units/grade;
  evaluations also include major) — robust to title tweaks and row order. Cap:
  `DEDUP_MAX_COPIES = 2` identical copies; a 3rd identical submission stores
  nothing and reuses the canonical (oldest) id so evaluations still link; a 3rd
  identical evaluation is skipped (response `duplicate: true`, UI shows "already
  in the research bank"). Same courses with a DIFFERENT major = not a duplicate.
  `bank_dedupe_cleanup()` runs at server startup: retroactively deletes surplus
  rows (keeps oldest) + their stored PDFs. Fingerprint column auto-migrated onto
  pre-existing DBs. All verified: 3x upload → 2 rows + id reuse; 3x evaluate →
  2 rows + dup flag; forced surplus row removed by cleanup. Bank reset to empty.
- **Submission bank (2026-07-22k)**: SQLite at `data/bank.db` (stdlib, no deps) —
  `submissions` (id, source pdf/pdf-jhu-internal/pdf-ai/manual, school, system,
  parser, pdf_path, courses_json, warnings_json) + `evaluations` (linked by
  submission_id: corrected courses, model results, totals, semesters). Raw PDFs
  kept at `data/bank/pdfs/<id>.pdf`. CONSENT-GATED: checked-by-default consent
  checkbox in UI; consent=0 stores nothing (verified). De-identified by design:
  student names never written to DB (verified no leakage); names exist only in
  retained PDFs, disclosed in consent text. Manual entries create a submission at
  evaluate time. Reporting: GET /api/bank/stats (counts, schools, bucket totals),
  GET /api/bank/export (full de-identified dump — the JHU-admissions dataset).
  Test rows wiped after verification; bank starts empty.
- **Audit petition what-if (2026-07-22j)**: removed the always-zero "Won by
  petition" / "Pending petitions" chips from the audit summary; Direct/Generic
  chips now count all transfer credits. New `#petition-whatif` toggle chip:
  "What if my petitions win? +X cr" flips ALL petition checkboxes on (state
  synced both ways, checkboxes now render from state.petitionsOn), recomputes
  the audit; active state reads "Petitions assumed won — undo". Browser-verified
  round trip: 2.8 → 7.5 → 2.8 applied credits.
- **Filterable evaluation table (2026-07-22i)**: the four bucket chips above the
  model-evaluation table are toggle filters (first click solos a bucket, clicking
  the solo again restores all; multi-select after that; dimmed = off, aria-pressed
  kept in sync) + a text search box (matches any cell text) + a "showing X of N"
  counter. Browser-verified: solo, restore, and search paths.
- **Blank defaults + school autocomplete (2026-07-22h)**: plan pickers start
  empty ("— select your major —"; audit shows a pick-a-major hint until chosen);
  no prefilled school/courses anywhere. `data/us-colleges.json` = 2,337 US
  college names (Hipo university-domains-list, MIT license); `GET /api/schools?q=`
  serves top-8 matches (prefix-ranked); frontend uses a native `<datalist>`
  with 180ms debounce on the school input. US-only scope by design.
- **Visual redesign (2026-07-22g)**: sample-student flow removed (button, loader,
  JS path — `web/sample-student.json` kept on disk for tests only). Design system:
  all tokens in the `:root` block at the top of `web/styles.css` (brand/hero
  colors, surfaces, ink, status colors, radius, shadow, font) with a dark-mode
  override block; inline SVG icon sprite in `index.html` (11 stroke symbols
  `#i-*`, currentColor) used via `ic(name)` helper in app.js — all emoji replaced;
  branded gradient hero + `favicon.svg` (cap-on-blue). Verified in browser:
  structure, icons render (40+ in checklists), dark tokens apply, 86 majors.
- **Content-based matching (2026-07-22f)**: 1,492 official course descriptions
  harvested one-time into `data/course-descriptions/*.json` (JHU: bio/chem/
  physics/math/Carey-BU667+EN660/pubhealth/biophysics = 515; UCI: biosci/chem/
  physics/math/misc = 977). `description_similarity()` = local TF-IDF cosine over
  the corpus — ZERO tokens per comparison after the one-time harvest. Calibrated
  on ground-truth pairs: true equivalencies score 0.056–0.28 (median 0.10 = full
  credit), false pairs < 0.04 → cosine < 0.035 with both descriptions present is
  NEGATIVE evidence (−0.25, "descriptions cover different content"). Matching
  rules hardened: FRAMING_WORDS (principles/intro/general/lab/numerals) carry no
  weight — killed the "Principles of Public Health → Principles of Finance" false
  match; single shared content word capped at 0.45; lab/lecture mismatch capped
  at 0.45 (never "strong"); registrar abbreviations expanded (FIN/MANAGRL/ACCTG…).
  Verified: Orgo Lab ← CHEM 51LB/LC 0.99 "same material"; Physics Lab ← correctly
  none (UCI 3A has no lab); Finance ← none from PUBHLTH but MGMT 109 Managerial
  Finance surfaces. Full syllabi don't exist centrally at JHU — descriptions are
  the scalable content layer; syllabus upload per-petition is the last mile (backlog).
- **Reverse slot matching (2026-07-22e)**: `POST /api/slot-candidates` — for every
  UNFILLED requirement slot, scores the student's unused transcript courses and
  returns the top 3 petition candidates with strength (strong/moderate/possible)
  and a plain-English rationale. Rendered inline under each ✗ slot in the audit.
  Scoring: ground-truth equivalency hit = 1.0 ("a petition for this exact course
  was accepted"); else token-Jaccard on titles + same-department bonus (DEPT_KEYWORDS
  maps JHU dept numbers → discipline words) − cross-discipline penalty − lab/lecture
  mismatch penalty. `laboratory`→`lab` added to ABBREV so lab slots match lab courses.
  Candidate pool excludes courses already filling a slot + includes generic TR credits
  (so "upgrade my generic credit to the real course" petitions surface). Verified on
  the founder's transcript: Orgo Lab slot → CHEM 51LB/51LC @0.97 (their real pending
  petition), Physics Lab → PHYSICS 3A ranked above chem labs, Calc I → correctly
  nothing (the true gap).
- **Layout-aware extractor (2026-07-22d)**: `parse_with_layout()` uses pdfplumber
  (MIT license — chosen over AGPL PyMuPDF for a hosted site; confirmed by research
  workflow wf_10d23b6c-bb0, which also found NO production-worthy open-source
  transcript parser exists — every GitHub one is welded to a single school, and
  general ones just wrap an LLM). Clusters words into visual rows by y-coordinate,
  then anchors on the reliable NUMBER→UNITS→GRADE column triple (never confuses the
  units column with grade-points). `subject_start()` merges two-word subjects only
  when the token before the number is a known qualifier (SCI/ST/STU/ENG/…), so
  title words like "CALCULUS II MATH" don't get swallowed. Validated: a second UCI
  format (columnar "unofficial" layout, econ major) that previously failed now
  extracts 41/41 courses cleanly; official UCI still 32 via text parser; JHU 40.
  Parse order in the endpoint: JHU-internal → text format-voting → layout-aware →
  AI fallback → manual. Scanned PDFs (no text layer) → distinct 422.
- **Layered universal parsing (2026-07-22c)**: parse-transcript now runs
  (1) JHU-internal parser → (2) deterministic **format-voting** parser
  (title-first UCI style + two generic subject-first patterns; winner needs ≥3
  line matches) → (3) **AI extraction fallback** via Claude CLI on PATH or
  ANTHROPIC_API_KEY (neither present on this machine — the failure message tells
  the user how to enable it) → (4) honest failure + manual entry. Scanned PDFs
  (no text layer) get a distinct 422 message; OCR is backlog. Identity extraction
  everywhere: student name (JHU label style, "Name:" labels, UCI ID-row style) +
  school + term system, shown in the status line. Verified: UCI 32/32
  (title-first wins the vote), JHU name detection, synthetic SUNY-style
  transcript 7/7 via subject-first pattern, blank PDF → 422.
- **Unified confirm-first flow (2026-07-22b)**: upload → backend extracts →
  editable confirmation list ALWAYS shown (JHU internal: Code/Title/Cr/Grade/
  Term/Type rows, button "run the audit"; external: Subject/Number/Title/Units/
  Grade rows, button "run the evaluation model") → on confirm the model runs and
  the audit auto-renders below it. Estimated enrolled credits are fixable right
  in the confirm table. Both paths browser-verified. Known gaps: enrolled-credit estimates can
  shift the projection by a semester; parsed transcripts carry no BIOL-UL POS
  tags, so the electives group reads unmatched and inflates remaining credits
  (POS-tag source = Schedule of Classes, in backlog).

## Backlog

1. Finish transcript ingestion (above).
2. Re-harvest the ~25 programs the interrupted run didn't finish (index of all 152
   in `subagents/workflows/wf_52470fa8-a72/journal.jsonl`; compare against files on
   disk; reuse scratchpad script pattern — embed list, LF endings, hardcoded paths).
3. Migrate v1 requirement files to v2 schema (structured alternatives).
4. Archived-catalogue harvest for earlier cohorts (user's cohort = 2025-26 edition!).
5. FA distribution audit (needs cohort FA numbers + FA tags per course; transfer
   courses never auto-carry FA1/FA4.1/FA6).
6. Policy research workflow died at 2/5 agents (session limit) — JHU policy +
   existing-tools landscape research can be re-run if needed.
7. Crowdsourcing loop: form for other transfer students' outcomes → grows the
   equivalency table beyond n=1.

## Known issues

- v1 notes-parser over-captures some alternatives (cosmetic; v2 schema fixes root cause).
- Browser-pane screenshots timed out under agent load; use accessibility tree / JS eval.
- Workflow `args` must never be relied on (arrived as string once → `undefined/` dir);
  embed data in scripts. Scripts need LF line endings (CRLF fails validation).
