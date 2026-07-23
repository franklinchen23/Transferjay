# TransferJay 🎓

**See which of your credits will transfer to Johns Hopkins, which are worth petitioning, and when you'll graduate — before you commit.**

TransferJay is a transfer-credit evaluator for incoming JHU students. Upload your
transcript (or type your courses), pick your intended majors and minors, and get:

- a per-course prediction — **likely direct equivalent / generic credit / worth
  petitioning / unlikely to transfer** — with a plain-English reason for each call,
- a requirement-by-requirement **degree audit** against your intended program,
- **petition suggestions**: for every unfilled requirement, the courses on your
  transcript most worth arguing for (with content-based evidence),
- a **"what if my petitions win?"** scenario toggle,
- a **graduation estimate** that respects JHU's real rules (120 credits, the
  60-credit external cap, the 60-credit residency rule, the 4-semester floor).

## Why this exists

I transferred from UC Irvine to Johns Hopkins without knowing that a big part of
my credits wouldn't come with me. Some courses had different names, some had
different syllabi, some had no JHU counterpart at all. I bargained with
departments for months — won some (all my biology core), am still fighting for
others (labs, physics), and lost some forever (9 quarter units of research,
gone). Nothing told me any of this *before* I enrolled.

TransferJay is the tool I wish I'd had. Its first dataset is my own transfer:
every prediction rule was validated against what actually happened to my credits.

## How it works

**Transcript ingestion** — a layered parser: a dedicated JHU-internal-transcript
parser → a format-voting text parser (handles multiple registrar layouts) → a
layout-aware extractor that rebuilds visual rows from PDF word coordinates and
anchors on the `NUMBER → UNITS → GRADE` column triple → an optional AI fallback
for unrecognized formats. Every extraction lands in an **editable review table**
— the student confirms before anything runs.

**Evaluation model** — ordered rules, cheapest evidence first:
1. grade gates (non-letter grades and below-C never transfer),
2. KSAS's non-transferable categories (research units, seminars, orientation),
3. a growing **equivalency database of real observed outcomes** (exact answers),
4. **content matching**: TF-IDF similarity over 1,400+ official course
   descriptions (JHU + feeder schools), calibrated on known-equivalent pairs —
   low similarity is used as *negative* evidence ("these courses cover different
   material"), not just weak evidence,
5. structural heuristics (labs rarely auto-transfer; same-department courses are
   petition candidates; 3-quarter sequences map to 2-semester pairs; ×⅔ unit
   conversion).

**Degree audit** — requirements for 120+ JHU majors and minors, harvested from
the public e-catalogue into structured JSON (requirement groups, course slots,
alternatives, POS-tag pools), evaluated against the student's direct-equivalent
credits. Generic credit correctly counts toward the 120 total without filling
requirement slots — the distinction that catches most transfers by surprise.

**Research bank** — with explicit consent (opt-out available, on by default and
clearly worded), submissions and model results are stored to improve predictions
and to build an evidence base for conversations with JHU about clearer transfer
rules. Privacy by design:

- student **names are never written to the database**,
- identical submissions are **deduplicated** (max 2 copies, content-fingerprinted),
- reading the bank requires an **admin key**; submitting doesn't,
- the collected data lives only on the server operator's machine.

## Honest accuracy

Validated against a real UCI→JHU transfer outcome (32 courses): with the
equivalency database active, predictions match reality bucket-for-bucket. Blind
(database disabled), the heuristic model alone gets the credit-vs-no-credit line
right on 30 of 32 courses — the two misses were rejections that surprised the
human too. Title-only matching is deliberately distrusted: one shared word is
never treated as proof of equivalence.

## Run it locally

```bash
pip install -r requirements.txt
python server.py
```

Then open `http://localhost:8377/web/`. The bank dashboard is at
`/bank?key=<admin key>` (key auto-generated at `data/admin-key.txt` on first
use). To deploy a public instance, see [DEPLOY.md](DEPLOY.md).

## Data sources

- [JHU e-catalogue](https://e-catalogue.jhu.edu/) (2026–27 edition) — program
  requirements and course descriptions
- Official UC Irvine catalogue — feeder-school course descriptions
- [Hipo university-domains-list](https://github.com/Hipo/university-domains-list)
  (MIT) — US college name autocomplete
- One consented, de-identified real transfer outcome as ground truth (mine)

## Not official

TransferJay estimates. The JHU registrar and departments decide. Requirements
differ by catalogue year; always confirm with your academic advisor. This
project is not affiliated with or endorsed by Johns Hopkins University.

## License

[MIT](LICENSE) — use it, fork it, build the same thing for your school.
(The *collected* research-bank data is not part of the repository and is not
covered by this license; it stays with the operator under the consent terms.)

## Roadmap

- OCR for scanned transcripts
- Outcome follow-up loop ("what did JHU actually decide?") to turn predictions
  into verified equivalencies
- Archived catalogue editions for earlier cohorts + Foundational Abilities audit
- Syllabus-upload petition builder (draft the department petition from evidence)
- More feeder schools' description corpora
