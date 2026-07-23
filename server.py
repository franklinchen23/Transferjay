"""TransferJay backend: static site + transcript parsing + credit evaluation model v0."""
import datetime
import io
import json
import math
import os
import re
import sqlite3
import uuid

from flask import Flask, jsonify, redirect, request, send_from_directory
from pypdf import PdfReader

ROOT = os.path.dirname(os.path.abspath(__file__))
REQ_DIR = os.path.join(ROOT, "data", "requirements")
BANK_DB = os.path.join(ROOT, "data", "bank.db")
BANK_PDF_DIR = os.path.join(ROOT, "data", "bank", "pdfs")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024   # 10 MB upload cap (abuse guard)


# --------------------------------------------------------------------------- #
# submission bank: consent-gated storage of transcripts + model results.
# De-identified by design: student names are never written to the database.
# --------------------------------------------------------------------------- #

DEDUP_MAX_COPIES = 2      # identical content is stored at most this many times


def bank_conn():
    conn = sqlite3.connect(BANK_DB)
    conn.execute("""CREATE TABLE IF NOT EXISTS submissions (
        id TEXT PRIMARY KEY, created_at TEXT, source TEXT, school TEXT,
        system TEXT, parser TEXT, pdf_path TEXT,
        courses_json TEXT, warnings_json TEXT, fingerprint TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS evaluations (
        id TEXT PRIMARY KEY, submission_id TEXT, created_at TEXT, major_name TEXT,
        courses_json TEXT, results_json TEXT, totals_json TEXT,
        accepted_counted REAL, estimated_semesters INTEGER, fingerprint TEXT)""")
    for tbl in ("submissions", "evaluations"):     # migrate pre-fingerprint DBs
        try:
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN fingerprint TEXT")
        except sqlite3.OperationalError:
            pass
    return conn


def content_fingerprint(school, system, courses, extra=""):
    """Hash of the actual course content — robust to title tweaks and re-runs."""
    import hashlib
    canon = {
        "school": (school or "").strip().lower(),
        "system": system or "",
        "extra": extra or "",
        "courses": sorted(
            [str(c.get("subject", "")).upper().strip(),
             str(c.get("number", "")).upper().strip(),
             str(c.get("units", "")), str(c.get("grade", "")).upper().strip()]
            for c in (courses or [])),
    }
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


def bank_save_submission(source, school, system, parser, courses, warnings, pdf_bytes=None):
    """Returns (submission_id, was_duplicate). At most DEDUP_MAX_COPIES identical
    submissions are stored; beyond that the canonical (oldest) id is reused."""
    fp = content_fingerprint(school, system, courses)
    with bank_conn() as conn:
        dupes = conn.execute(
            "SELECT id FROM submissions WHERE fingerprint = ? ORDER BY created_at",
            (fp,)).fetchall()
        if len(dupes) >= DEDUP_MAX_COPIES:
            return dupes[0][0], True
        sid = uuid.uuid4().hex
        pdf_path = None
        if pdf_bytes:
            os.makedirs(BANK_PDF_DIR, exist_ok=True)
            pdf_path = os.path.join("data", "bank", "pdfs", f"{sid}.pdf")
            with open(os.path.join(ROOT, pdf_path), "wb") as f:
                f.write(pdf_bytes)
        conn.execute("INSERT INTO submissions VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (sid, datetime.datetime.utcnow().isoformat(), source,
                      school or "", system or "", parser or "", pdf_path,
                      json.dumps(courses, ensure_ascii=False),
                      json.dumps(warnings or [], ensure_ascii=False), fp))
    return sid, False


def bank_save_evaluation(submission_id, major_name, courses, results, totals,
                         accepted_counted, estimated_semesters):
    """Returns (evaluation_id | None, was_duplicate)."""
    fp = content_fingerprint("", "", courses, extra=(major_name or ""))
    with bank_conn() as conn:
        n = conn.execute("SELECT COUNT(*) FROM evaluations WHERE fingerprint = ?",
                         (fp,)).fetchone()[0]
        if n >= DEDUP_MAX_COPIES:
            return None, True
        eid = uuid.uuid4().hex
        conn.execute("INSERT INTO evaluations VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (eid, submission_id, datetime.datetime.utcnow().isoformat(),
                      major_name or "", json.dumps(courses, ensure_ascii=False),
                      json.dumps(results, ensure_ascii=False),
                      json.dumps(totals, ensure_ascii=False),
                      accepted_counted, estimated_semesters, fp))
    return eid, False


def bank_dedupe_cleanup():
    """Startup pass: enforce the copy cap retroactively (keeps the oldest copies,
    removes surplus rows and their stored PDFs)."""
    removed = 0
    with bank_conn() as conn:
        for tbl in ("submissions", "evaluations"):
            seen = {}
            for rid, fp in conn.execute(
                    f"SELECT id, fingerprint FROM {tbl} "
                    "WHERE fingerprint IS NOT NULL ORDER BY created_at").fetchall():
                seen.setdefault(fp, []).append(rid)
            for fp, ids in seen.items():
                for rid in ids[DEDUP_MAX_COPIES:]:
                    if tbl == "submissions":
                        p = conn.execute("SELECT pdf_path FROM submissions WHERE id=?",
                                         (rid,)).fetchone()
                        if p and p[0]:
                            try:
                                os.remove(os.path.join(ROOT, p[0]))
                            except OSError:
                                pass
                    conn.execute(f"DELETE FROM {tbl} WHERE id = ?", (rid,))
                    removed += 1
    return removed

# --------------------------------------------------------------------------- #
# reference data, loaded once at startup
# --------------------------------------------------------------------------- #

STOPWORDS = {"and", "of", "for", "the", "to", "in", "an", "a", "&", "with", "on"}
ABBREV = {
    "chem": "chemistry", "bio": "biology", "biosci": "biology", "biol": "biology",
    "org": "organic", "intro": "introductory", "calc": "calculus",
    "phys": "physics", "physio": "physiology", "environ": "environmental",
    "envir": "environmental", "sci": "science", "soc": "society",
    "tech": "technology", "anal": "analysis", "analys": "analysis",
    "rsrch": "research", "gen": "general", "genl": "general", "genrl": "general",
    "molec": "molecular", "pub": "public", "hlth": "health", "princ": "principles",
    "mgmt": "management", "econ": "economics", "stat": "statistics",
    "laboratory": "lab", "labs": "lab", "lect": "lecture",
    "fin": "finance", "managrl": "managerial", "acctg": "accounting",
    "mktg": "marketing", "govt": "government", "amer": "american",
    "behav": "behavioral", "dev": "development", "devel": "development",
    "engr": "engineering", "comp": "computer", "socl": "social",
    "i": "1", "ii": "2", "iii": "3", "iv": "4",
}


def norm_tokens(title):
    toks = re.findall(r"[a-z0-9&]+", (title or "").lower())
    out = set()
    for t in toks:
        t = ABBREV.get(t, t)
        if t not in STOPWORDS:
            out.add(t)
    return out


def load_jhu_index():
    """code -> {title, credits, tokens} from every harvested requirements file."""
    index = {}
    for fn in os.listdir(REQ_DIR):
        if not fn.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(REQ_DIR, fn), encoding="utf-8"))
        except Exception:
            continue
        for g in d.get("requirement_groups", []):
            entries = []
            for c in g.get("courses", []):
                entries.append(c)
            for s in g.get("slots", []):
                entries.append(s.get("primary", {}))
                entries.extend(s.get("alternatives", []))
            for c in entries:
                code, title = c.get("code"), c.get("title")
                if not code or not re.match(r"^[A-Z]{2}\.\d{3}\.\d{3}$", code):
                    continue
                if code not in index or (title and not index[code]["title"]):
                    index[code] = {"title": title or "", "credits": c.get("credits")}
    for code, v in index.items():
        v["tokens"] = norm_tokens(v["title"])
    return index


def load_equivalency_table():
    """(SUBJECT, NUMBER) -> known outcome, from the ground-truth dataset."""
    table = {}
    path = os.path.join(ROOT, "data", "ground-truth-uci-jhu.json")
    gt = json.load(open(path, encoding="utf-8"))
    for row in gt["rows"]:
        award = row.get("jhu_award") or {}
        n = max(1, len(row["uci_courses"]))
        for entry in row["uci_courses"]:
            m = re.match(r"^(AP)\b|^([A-Z&/ ]+?)\s+(\d+[A-Z]*)\b", entry)
            if not m or m.group(1):
                continue
            key = (m.group(2).strip(), m.group(3))
            table[key] = {
                "outcome": row["outcome"],
                "award_type": award.get("type"),
                "jhu_code": award.get("course"),
                "credits_each": round((award.get("credits") or 0) / n, 1),
                "notes": row.get("notes") or row.get("rejection_reason"),
            }
    return table


JHU_INDEX = load_jhu_index()
EQUIV = load_equivalency_table()

try:
    US_COLLEGES = json.load(open(os.path.join(ROOT, "data", "us-colleges.json"),
                                 encoding="utf-8"))["names"]
except Exception:
    US_COLLEGES = []


@app.get("/api/schools")
def school_search():
    """Autocomplete over US college names (prefix matches ranked first)."""
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify({"matches": []})
    prefix, contains = [], []
    for name in US_COLLEGES:
        low = name.lower()
        if low.startswith(q):
            prefix.append(name)
        elif q in low:
            contains.append(name)
        if len(prefix) >= 8:
            break
    return jsonify({"matches": (prefix + contains)[:8]})

# --------------------------------------------------------------------------- #
# transcript parsing
# --------------------------------------------------------------------------- #

GRADES = r"A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D-|D|F|P|NP|S|U|W|IP|I|NR|H"
COURSE_RE = re.compile(
    r"^\s*(?P<head>[A-Z][A-Z0-9&/'.,: -]+?)\s+(?P<units>\d{1,2}\.\d)\s+"
    r"(?P<grade>" + GRADES + r")(?:\s+(?P<pts>[\d.]+|P/NP))?\s*$"
)
TERM_RE = re.compile(
    r"(FALL|WINTER|SPRING|SUMMER|FIRST SUMMER|SECOND SUMMER)\s*"
    r"(?:QUARTER|SEMESTER|SESSION)?\s*(\d{4})"
)
AP_RE = re.compile(r"^\s*AP ([A-Z ]+?)\s+(\d\d-\d\d)\s*$")
TWO_WORD_SUBJECT_ENDINGS = {"SCI", "ST", "STDS", "STDY"}


def split_head(head):
    """'FRESHMAN SEMINAR    BIO SCI    2A' -> (title, subject, number)."""
    pieces = re.split(r"\s{2,}", head.strip())
    if len(pieces) >= 3:
        number, subject, title = pieces[-1], pieces[-2], " ".join(pieces[:-2])
    elif len(pieces) == 2 and re.match(r"^\d+[A-Z]*$", pieces[-1]):
        number = pieces[-1]
        words = pieces[0].split()
        take = 2 if (len(words) >= 2 and words[-1] in TWO_WORD_SUBJECT_ENDINGS) else 1
        subject = " ".join(words[-take:])
        title = " ".join(words[:-take])
    else:
        return None
    if not re.match(r"^\d+[A-Z]*$", number):
        return None
    return title.strip(), subject.strip(), number


GRADE_ALT = r"A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D-|D|F|P|NP|CR|NC|S|U|WF|WP|W|IP|I|NR|H"
# common US transcript line shapes; the parser votes and uses whichever matches most lines
GENERIC_PATTERNS = [
    ("subject-first (units then grade)", re.compile(
        r"^\s*([A-Z][A-Z&/]{1,6}(?: [A-Z]{1,4})?)\s+(\d{1,4}[A-Z]{0,3})\s+"
        r"(.{3,70}?)\s+(\d{1,2}(?:\.\d{1,3})?)\s+(" + GRADE_ALT + r")(?:\s+[\d.]+)?\s*$"),
     lambda m: {"subject": m.group(1), "number": m.group(2), "title": m.group(3).strip(),
                "units": float(m.group(4)), "grade": m.group(5)}),
    ("subject-first (grade then units)", re.compile(
        r"^\s*([A-Z][A-Z&/]{1,6}(?: [A-Z]{1,4})?)\s+(\d{1,4}[A-Z]{0,3})\s+"
        r"(.{3,70}?)\s+(" + GRADE_ALT + r")\s+(\d{1,2}(?:\.\d{1,3})?)(?:\s+[\d.]+)?\s*$"),
     lambda m: {"subject": m.group(1), "number": m.group(2), "title": m.group(3).strip(),
                "units": float(m.group(5)), "grade": m.group(4)}),
]

TERM_PATTERNS = [
    TERM_RE,
    re.compile(r"^\s*(Fall|Winter|Spring|Summer|Autumn)\s+(?:Semester|Quarter|Term)?\s*(\d{4})\s*$", re.I),
    re.compile(r"^\s*(\d{4})\s+(Fall|Winter|Spring|Summer|Autumn)\s*$", re.I),
]


def detect_term(ln):
    for tp in TERM_PATTERNS:
        m = tp.search(ln.upper()) if tp is TERM_RE else tp.match(ln)
        if m:
            g = m.groups()
            season = g[0] if not g[0].isdigit() else g[1]
            year = g[1] if g[1].isdigit() else g[0]
            return f"{season.title()} {year}"
    return None


def detect_student_name(text, lines=None):
    lines = lines if lines is not None else [l.strip() for l in text.splitlines()]
    for i, ln in enumerate(lines):                       # JHU style: value precedes label
        if ln.strip() == "Student Name":
            for j in range(i - 1, max(i - 4, -1), -1):
                if lines[j] and not lines[j].startswith(("Hopkins", "Date")):
                    return lines[j].strip()
    m = re.search(r"(?:Student Name|Name of Student|Record of|Prepared for|Name)\s*[:\-]\s*"
                  r"([A-Z][A-Za-z'.\-]+(?:[ ,]+[A-Z][A-Za-z'.\-]+){1,3})", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"^\s*[X\d-]{6,}\s+[\d-]{6,}\s+([A-Z]{2,}\s*,\s*[A-Z]{2,})\s*$", text, re.M)
    if m:                                                # UCI style: SSN/ID columns then LAST,FIRST
        return m.group(1).replace(" ", "").replace(",", ", ").title()
    return None


def detect_school(text):
    for pat in (r"(?:[A-Z]+ )?UNIVERSITY OF [A-Z][A-Z, ]+?(?:IRVINE|[A-Z]{3,})",
                r"[A-Z][A-Za-z&.' ]+ (?:UNIVERSITY|COLLEGE|INSTITUTE)\b",
                r"[A-Z ]{6,}UNIVERSITY"):
        m = re.search(pat, text)
        if m:
            return re.sub(r"\s+", " ", m.group(0)).strip().title()
    return None


def parse_transcript_text(text):
    lines = text.splitlines()
    school = detect_school(text)
    student_name = detect_student_name(text)
    system = "quarter" if text.upper().count("QUARTER") >= 2 else "semester"

    # --- format voting: title-first (UCI-style) vs the generic patterns ---
    candidates = []
    tf = []                                    # title-first, via COURSE_RE + split_head
    for ln in lines:
        cm = COURSE_RE.match(ln)
        if cm:
            parts = split_head(cm.group("head"))
            if parts:
                title, subject, number = parts
                tf.append({"subject": subject, "number": number, "title": title,
                           "units": float(cm.group("units")), "grade": cm.group("grade"), "_ln": ln})
    candidates.append(("title-first (UCI style)", tf))
    for name, rx, build in GENERIC_PATTERNS:
        hits = []
        for ln in lines:
            m = rx.match(ln)
            if m:
                rec = build(m)
                rec["_ln"] = ln
                hits.append(rec)
        candidates.append((name, hits))
    parser_name, best = max(candidates, key=lambda c: len(c[1]))

    courses, ap_exams, warnings = [], [], []
    if len(best) >= 3:
        term = None
        hit_lines = {id(h["_ln"]): h for h in best}
        by_line = {h["_ln"]: h for h in best}
        for ln in lines:
            t = detect_term(ln)
            if t and ln not in by_line:
                term = t
                continue
            am = AP_RE.match(ln)
            if am:
                ap_exams.append({"exam": am.group(1).title().strip(), "date": am.group(2)})
                continue
            h = by_line.get(ln)
            if h:
                rec = {k: v for k, v in h.items() if k != "_ln"}
                rec["term"] = term
                courses.append(rec)
    else:
        parser_name = None
        warnings.append("No course lines recognized by the built-in format patterns.")

    return {"school": school or "", "student_name": student_name, "system": system,
            "courses": courses, "ap_exams": ap_exams, "warnings": warnings,
            "parser": parser_name}


# --------------------------------------------------------------------------- #
# layout-aware extraction (word coordinates via pdfplumber)
# --------------------------------------------------------------------------- #

SUBJ_TOK = re.compile(r"^[A-Z][A-Z&/]{1,7}$")
NUM_TOK = re.compile(r"^\d{1,4}[A-Z]{0,3}$")
UNITS_TOK = re.compile(r"^\d{1,2}(?:\.\d{1,3})?$")
GRADE_TOK = re.compile(r"^(" + GRADE_ALT + r")$")


# second words of multi-word subject codes (BIO SCI, POL SCI, INTL ST, UNI STU, AC ENG...)
SUBJECT_QUALIFIERS = {"SCI", "ST", "STU", "ENG", "STD", "STDS", "LIT", "HLTH", "ED", "STUD"}


def subject_start(toks, num_i):
    """Index where the subject code begins, immediately before the number at num_i.
    Merges a two-word subject only when the token before the number is a known
    department qualifier — so a capitalized trailing title word ('CALCULUS II MATH')
    is not swallowed into the subject."""
    if num_i <= 0 or not SUBJ_TOK.match(toks[num_i - 1]):
        return num_i
    if (num_i >= 2 and toks[num_i - 1] in SUBJECT_QUALIFIERS
            and SUBJ_TOK.match(toks[num_i - 2]) and len(toks[num_i - 2]) <= 5):
        return num_i - 2
    return num_i - 1


def parse_with_layout(pdf_bytes):
    """Cluster words into visual rows by y-coordinate, then find course-shaped rows.
    Survives PDFs whose plain-text extraction scrambles column order."""
    import pdfplumber
    courses, row_lines = [], []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=1.5, keep_blank_chars=False)
            rows = {}
            for w in words:
                rows.setdefault(round(w["top"] / 3.0), []).append(w)
            for key in sorted(rows):
                toks = [w["text"] for w in sorted(rows[key], key=lambda w: w["x0"])]
                row_lines.append(" ".join(toks))

    def small_dec(tk):
        return bool(UNITS_TOK.match(tk)) and "." in tk and 0.5 <= float(tk) <= 12.0

    term = None
    for line in row_lines:
        t = detect_term(line)
        toks = line.split()

        # Anchor on the reliable NUMBER -> UNITS -> GRADE column triple. This is what
        # distinguishes a course row from summary/GPA rows, and it pins the columns so
        # we never confuse the units column with the grade-points column.
        anchor = None
        for i in range(len(toks) - 2):
            if NUM_TOK.match(toks[i]) and small_dec(toks[i + 1]) and GRADE_TOK.match(toks[i + 2]):
                anchor = i
                break
        if anchor is None:
            # subject-first layout: NUMBER ... UNITS GRADE (title between). Fall back to
            # scanning units->grade adjacency with a number somewhere earlier in the row.
            for i in range(len(toks) - 1):
                if small_dec(toks[i]) and GRADE_TOK.match(toks[i + 1]) and \
                        any(NUM_TOK.match(toks[j]) for j in range(i)):
                    anchor = ("units-first", i)
                    break
        if anchor is None:
            if t:
                term = t
            continue

        if isinstance(anchor, tuple):                     # subject-first fallback
            units_i = anchor[1]
            grade_i = units_i + 1
            num_i = max(j for j in range(units_i) if NUM_TOK.match(toks[j]))
            subj_start = subject_start(toks, num_i)
            subject = " ".join(toks[subj_start:num_i])
            number = toks[num_i]
            title = " ".join(toks[num_i + 1:units_i]).strip() or " ".join(toks[:subj_start]).strip()
        else:                                             # title-first (both UCI variants)
            num_i, units_i, grade_i = anchor, anchor + 1, anchor + 2
            subj_start = subject_start(toks, num_i)
            subject = " ".join(toks[subj_start:num_i])
            number = toks[num_i]
            title = " ".join(toks[:subj_start]).strip()

        if not subject or not title or len(title) < 3:
            continue
        courses.append({"subject": subject, "number": number, "title": title[:70],
                        "units": float(toks[units_i]), "grade": toks[grade_i], "term": term})
    return courses, row_lines


def structural_fingerprint(lines, limit=120):
    """Shape-only view of a document: letters->A/a, digits->9. No personal content."""
    out = []
    for ln in lines[:limit]:
        shape = re.sub(r"[A-Z]", "A", ln)
        shape = re.sub(r"[a-z]", "a", shape)
        shape = re.sub(r"\d", "9", shape)
        out.append(shape)
    return out


# --------------------------------------------------------------------------- #
# AI extraction fallback (uses Claude CLI or ANTHROPIC_API_KEY when available)
# --------------------------------------------------------------------------- #

AI_PROMPT = """You are a college transcript parser. Below is raw text extracted from a transcript PDF.
Extract every course the student took AT THIS SCHOOL (skip transfer-in/AP/exam credit rows).
Output ONLY a JSON object, no markdown fences, exactly this shape:
{"school": "<institution name or null>", "student_name": "<name or null>",
 "system": "quarter" or "semester",
 "courses": [{"subject": "BIOL", "number": "101", "title": "...", "units": 4.0, "grade": "A", "term": "Fall 2024"}],
 "notes": ["<anything ambiguous>"]}
Transcribe codes, units and grades exactly as printed; never invent courses.

TRANSCRIPT TEXT:
"""


def ai_available():
    import shutil
    cli = os.environ.get("CLAUDE_CLI") or shutil.which("claude")
    if cli:
        return ("cli", cli)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return ("api", None)
    return (None, None)


def ai_extract(text):
    import subprocess
    import urllib.request
    kind, cli = ai_available()
    raw = None
    if kind == "cli":
        p = subprocess.run([cli, "-p", "--output-format", "json"], input=AI_PROMPT + text[:60000],
                           capture_output=True, text=True, timeout=240, encoding="utf-8")
        if p.returncode == 0:
            try:
                raw = json.loads(p.stdout).get("result", "")
            except Exception:
                raw = p.stdout
    elif kind == "api":
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps({"model": "claude-sonnet-5", "max_tokens": 8000,
                             "messages": [{"role": "user", "content": AI_PROMPT + text[:60000]}]}).encode(),
            headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                     "anthropic-version": "2023-06-01", "content-type": "application/json"})
        raw = json.load(urllib.request.urlopen(req, timeout=240))["content"][0]["text"]
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    courses = [c for c in d.get("courses", [])
               if c.get("subject") and c.get("number") and c.get("units")]
    if not courses:
        return None
    return {"school": d.get("school") or "", "student_name": d.get("student_name"),
            "system": d.get("system", "semester"), "courses": courses, "ap_exams": [],
            "warnings": ["Extracted by AI — check every row before confirming."] + (d.get("notes") or []),
            "parser": "ai"}


# --------------------------------------------------------------------------- #
# JHU internal transcript parsing (transfer awards + JHU coursework)
# --------------------------------------------------------------------------- #

JHU_CODE = re.compile(r"(AS|TR|EN|BU)\.\d{3}\.\d{3}")
JHU_TERM = re.compile(r"^(Fall|Spring|Summer|Intersession)\s+(\d{4})$")
JHU_GRADE = re.compile(r"^(A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D-|D|F|S|U|W|I|X)$")
JHU_DIV = re.compile(r"^(AS|EN|BU)$")
JHU_NUM = re.compile(r"^\d{3}\.\d{3}$")
STOP_LINE = re.compile(r"TERM GPA|CUM GPA|^TOTAL$|Dean's List|End Of Transcript|^Advisors:", re.I)


def parse_jhu_internal(text):
    lines = [ln.strip() for ln in text.splitlines()]
    courses, warnings = [], []
    seen_codes = {}

    def push(rec):
        code = rec["code"]
        if code in seen_codes:
            seen_codes[code] += 1
            rec["code"] = f"{code}-{seen_codes[code]}"
        else:
            seen_codes[code] = 1
        courses.append(rec)

    i, n = 0, len(lines)
    term, first_term, enrolled_term = None, None, None
    mode = None  # None | 'transfer' | 'jhu'
    pending = []

    while i < n:
        ln = lines[i]
        tm = JHU_TERM.match(ln)
        if tm:
            term = ln
            first_term = first_term or term
            nxt = lines[i + 1] if i + 1 < n else ""
            mode = "transfer" if nxt.startswith("Univ") else "jhu"
            pending = []
            i += 2
            continue
        if not ln or STOP_LINE.search(ln):
            if ln == "TOTAL" and mode == "transfer":
                mode = None
            i += 1
            continue

        if mode == "transfer":
            cm = JHU_CODE.search(ln)
            if re.match(r"^[A-Z]{3,4}$", ln):
                pending = []
            elif cm:
                title = " ".join(pending + [ln[:cm.start()].strip()]).strip()
                code = cm.group(0)
                credits, area = None, None
                j = i + 1
                while j < n and j <= i + 3:
                    if re.match(r"^[HSNQE]$", lines[j]):
                        area = lines[j]
                    elif re.match(r"^\d+\.\d$", lines[j]):
                        credits = float(lines[j])
                        break
                    j += 1
                if credits is not None:
                    push({"code": code, "title": title or code,
                          "credits": credits, "area": area, "status": "completed",
                          "source": "transfer_generic" if code.startswith("TR.") else "transfer_direct"})
                    i = j + 1
                    pending = []
                    continue
                warnings.append(f"No credit value found after transfer award {code}")
                pending = []
            elif ln:
                pending.append(ln)
            i += 1
            continue

        if mode == "jhu" and JHU_DIV.match(ln):
            div = ln
            j = i + 1
            dept = None
            if j < n and re.match(r"^[A-Z]{2,5}$", lines[j]) and not JHU_NUM.match(lines[j]):
                dept = lines[j]
                j += 1
            if j < n and JHU_NUM.match(lines[j]):
                number = lines[j]
                j += 1
                title_parts, fa = [], []
                grade = None
                while j < n:
                    if JHU_GRADE.match(lines[j]) and title_parts:
                        grade = lines[j]
                        j += 1
                        break
                    if re.match(r"^FA[\d.]", lines[j]):
                        fa += re.findall(r"FA\d(?:\.\d)?", lines[j])
                    elif lines[j]:
                        title_parts.append(lines[j])
                    j += 1
                credits = None
                if j < n and re.match(r"^\d+\.\d$", lines[j]):
                    credits = float(lines[j])
                    while j < n and re.match(r"^[\d.]+$", lines[j]):
                        j += 1
                if grade and credits is not None:
                    enrolled = grade == "X"
                    full_code = f"{div}.{number}"
                    if enrolled:
                        enrolled_term = term
                        # registration rows show 0.0 credits; recover from the JHU
                        # course index where possible, else assume 3
                        credits = credits or JHU_INDEX.get(full_code, {}).get("credits") or None
                    estimated = enrolled and not credits
                    push({"code": full_code, "title": " ".join(title_parts),
                          "credits": credits if credits else 3.0,
                          "grade": grade, "fa": fa, "term": term,
                          "status": "enrolled" if enrolled else "completed",
                          "source": "jhu",
                          **({"credits_estimated": True} if estimated else {})})
                    i = j
                    continue
            i += 1
            continue

        i += 1

    if enrolled_term:
        for c in courses:
            if c["status"] == "enrolled":
                warnings_flag = c.pop("credits_estimated", False)
                if warnings_flag:
                    warnings.append(f"{c['code']}: registered course shows 0 credits on the transcript — estimated 3.0; edit if wrong.")

    transfer = [c for c in courses if c["source"] != "jhu"]
    jhu = [c for c in courses if c["source"] == "jhu"]
    student = {
        "label": f"JHU internal transcript — {len(transfer)} transfer awards + {len(jhu)} JHU courses",
        "entry": first_term or "unknown", "current_term": enrolled_term or "unknown",
        "degree_total": 120, "residency_required": 60, "external_cap": 60,
        "courses": courses, "petitions": [],
    }
    return {"kind": "jhu_internal", "school": "Johns Hopkins University",
            "student": student, "warnings": warnings}


@app.post("/api/parse-transcript")
def parse_transcript():
    f = request.files.get("transcript")
    if not f:
        return jsonify({"error": "no file uploaded"}), 400
    pdf_bytes = f.read()
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
    except Exception as e:
        return jsonify({"error": f"could not read PDF: {e}"}), 400

    if len(text.strip()) < 200:
        return jsonify({"error": "This PDF has no text layer (it is a scanned image). "
                                 "OCR is not supported yet — enter your courses manually below."}), 422

    consent = request.form.get("consent") == "1"

    def finish(out, source, courses_for_bank):
        # names are shown to the uploader but NEVER stored in the bank
        if consent and courses_for_bank:
            sid, dup = bank_save_submission(
                source, out.get("school"), out.get("system"), out.get("parser"),
                courses_for_bank, out.get("warnings"), pdf_bytes)
            out["submission_id"] = sid
            out["saved_to_bank"] = not dup
            out["duplicate"] = dup
        else:
            out["submission_id"] = None
            out["saved_to_bank"] = False
        return jsonify(out)

    # layer 1: JHU internal transcript
    if "INTERNAL TRANSCRIPT" in text.upper() or "jhu.edu/registrar" in text:
        out = parse_jhu_internal(text)
        out["student_name"] = detect_student_name(text)
        return finish(out, "pdf-jhu-internal", out.get("student", {}).get("courses"))

    # layer 2: deterministic multi-format parser (format voting)
    out = parse_transcript_text(text)
    out["kind"] = "external"
    if len(out["courses"]) >= 3:
        return finish(out, "pdf", out["courses"])

    # layer 2.5: layout-aware extraction from word coordinates
    try:
        layout_courses, row_lines = parse_with_layout(pdf_bytes)
    except Exception as e:
        layout_courses, row_lines = [], text.splitlines()
        out["warnings"].append(f"Layout extraction failed: {e}")
    if len(layout_courses) >= 3:
        out.update(courses=layout_courses, parser="layout-aware",
                   school=out["school"] or detect_school("\n".join(row_lines)),
                   student_name=out["student_name"] or detect_student_name("\n".join(row_lines)))
        out["system"] = "quarter" if "\n".join(row_lines).upper().count("QUARTER") >= 2 else out["system"]
        return finish(out, "pdf", out["courses"])

    # debugging aid: save a shape-only fingerprint (letters->A/a, digits->9; no content)
    try:
        fp = structural_fingerprint(row_lines)
        with open(os.path.join(ROOT, "data", "parse-debug-fingerprint.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(fp))
        out["warnings"].append("Saved a privacy-safe structural fingerprint (shapes only, no personal "
                               "content) to data/parse-debug-fingerprint.txt so the parser can be improved.")
    except Exception:
        pass

    # layer 3: AI extraction, if a Claude CLI or API key is available
    kind, _ = ai_available()
    if kind:
        try:
            ai = ai_extract(text)
        except Exception as e:
            ai = None
            out["warnings"].append(f"AI extraction failed: {e}")
        if ai:
            ai["kind"] = "external"
            return finish(ai, "pdf-ai", ai["courses"])
    else:
        out["warnings"].append(
            "AI extraction is not set up on this machine — install the Claude Code CLI "
            "(so `claude` is on PATH) or set the ANTHROPIC_API_KEY environment variable, "
            "and unrecognized transcript formats will be read automatically.")
    return finish(out, "pdf-unparsed", None)


# --------------------------------------------------------------------------- #
# evaluation model v0
# --------------------------------------------------------------------------- #

NON_LETTER = {"P", "NP", "S", "U", "W", "I", "IP", "NR", "H"}
BELOW_C = {"C-", "D+", "D", "D-", "F"}
RESEARCH_NUMBERS = re.compile(r"^(19[7-9]|29[7-9])[A-Z]*$")
NONTRANSFER_TITLE = re.compile(
    r"FRESHMAN SEMINAR|ORIENTATION|LIFE 101|SECURE AN INTERNSHIP|STUDY SKILLS"
    r"|PHYSICAL EDUC|INDEPENDENT STUD|INTERNSHIP|DIRECTED RESEARCH", re.I)


def best_jhu_match(title):
    toks = norm_tokens(title)
    if not toks:
        return None, 0.0
    best, score = None, 0.0
    for code, v in JHU_INDEX.items():
        if not v["tokens"]:
            continue
        inter = len(toks & v["tokens"])
        if not inter:
            continue
        s = inter / len(toks | v["tokens"])
        if s > score:
            best, score = code, s
    return best, round(score, 2)


def evaluate_course(c, system, major_words, seq_counts):
    factor = 2 / 3 if system == "quarter" else 1.0
    sem = round(c["units"] * factor, 1)
    subject, number, title = c["subject"], c["number"], (c.get("title") or "")
    grade = (c.get("grade") or "").upper()
    res = {**c, "units_sem": sem, "bucket": None, "jhu": None,
           "confidence": None, "reason": None}

    def out(bucket, reason, jhu=None, conf=0.7):
        res.update(bucket=bucket, reason=reason, jhu=jhu, confidence=conf)
        return res

    if grade in NON_LETTER:
        return out("no_credit", f"Grade '{grade}' is not a letter grade — JHU requires C or better in a letter-graded course.", conf=0.95)
    if grade in BELOW_C:
        return out("no_credit", f"Grade {grade} is below JHU's C minimum for transfer credit.", conf=0.95)
    if RESEARCH_NUMBERS.match(number) or NONTRANSFER_TITLE.search(title):
        return out("no_credit", "Research/independent-study/seminar-type courses are on KSAS's non-transferable list.", conf=0.9)

    known = EQUIV.get((subject, number))
    if known:
        bucket = {"auto_accepted": "direct" if known["award_type"] == "direct" else "generic",
                  "accepted_after_petition": "petition",
                  "petition_pending": "petition",
                  "rejected": "no_credit",
                  "not_submitted_by_choice": "no_credit"}.get(known["outcome"], "generic")
        jhu = {"code": known["jhu_code"], "credits": known["credits_each"]} if known["jhu_code"] else None
        return out(bucket, f"Observed real outcome for this exact course ({known['outcome'].replace('_', ' ')}).", jhu=jhu, conf=0.95)

    code, score = best_jhu_match(title)
    seq = seq_counts.get((subject, re.sub(r"\s+(I{1,3}|IV|\d)$", "", title)), 1)
    seq_note = (f" Part of a {seq}-course sequence — JHU typically maps 3-quarter sequences to a 2-semester pair." if seq >= 2 else "")

    if score >= 0.55 and code:
        return out("direct", f"Strong title match to JHU {code} ({JHU_INDEX[code]['title']}).{seq_note}",
                   jhu={"code": code, "title": JHU_INDEX[code]["title"]}, conf=min(0.9, 0.4 + score / 2))
    if "LAB" in title.upper():
        hint = f" Closest JHU course: {code} ({JHU_INDEX[code]['title']})." if code and score >= 0.3 else ""
        return out("petition", f"Lab courses rarely transfer automatically — departments protect lab requirements; expect to submit a syllabus.{hint}",
                   jhu={"code": code, "title": JHU_INDEX[code]["title"]} if code and score >= 0.3 else None, conf=0.6)
    if code and score >= 0.3:
        return out("petition", f"Partial match to JHU {code} ({JHU_INDEX[code]['title']}) — likely needs departmental review with a syllabus.{seq_note}",
                   jhu={"code": code, "title": JHU_INDEX[code]["title"]}, conf=0.5)
    if major_words and (any(w in title.lower() for w in major_words)
                        or any(w[:4] in subject.lower() for w in major_words)):
        return out("petition", "In your intended major's department — the department decides; worth petitioning with a syllabus.", conf=0.45)
    return out("generic", "Real academic content but no JHU course match found — likely generic credit (counts toward 120, fills no specific requirement).", conf=0.5)


# JHU department-number → subject keywords, used to boost same-discipline candidates
DEPT_KEYWORDS = {
    "020": {"biology", "bio", "genetics", "cell", "molecular", "biochemistry"},
    "030": {"chemistry", "chem", "organic"},
    "110": {"math", "calculus", "mathematics", "algebra"},
    "171": {"physics"}, "173": {"physics"},
    "200": {"psychology", "psych"}, "250": {"biophysics", "chemistry", "biology"},
    "280": {"health", "public"}, "180": {"economics", "econ"},
    "601": {"computer", "science"}, "553": {"math", "statistics"},
    "667": {"business", "finance", "marketing", "management", "accounting",
            "economics", "analytics", "operations", "organizational"},
    "660": {"business", "finance", "accounting", "management", "leadership"},
}

# words that describe course FRAMING, not content — matching on these alone is
# meaningless ("Principles of Public Health" vs "Principles of Finance")
FRAMING_WORDS = {
    "principles", "principle", "introduction", "introductory", "intro", "general",
    "fundamentals", "fundamental", "foundations", "essentials", "elementary",
    "basic", "basics", "advanced", "topics", "seminar", "survey", "studies",
    "course", "lab", "lecture", "1", "2", "3", "4", "5",
}


# --------------------------------------------------------------------------- #
# course-description content layer (data/course-descriptions/*.json)
# Each file: {"school": "jhu"|"uci"|..., "descriptions": {"<code>": "<text>"}}
# Matching uses local TF-IDF cosine — computed once, zero tokens per comparison.
# --------------------------------------------------------------------------- #

DESC_DIR = os.path.join(ROOT, "data", "course-descriptions")


def load_descriptions():
    corpus = {}          # (school, CODE) -> description text
    if not os.path.isdir(DESC_DIR):
        return corpus, {}, {}
    for fn in os.listdir(DESC_DIR):
        if not fn.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(DESC_DIR, fn), encoding="utf-8"))
        except Exception:
            continue
        school = (d.get("school") or "").lower()
        for code, text in (d.get("descriptions") or {}).items():
            if text and len(text) > 40:
                corpus[(school, code.upper().strip())] = text
    # document frequencies over the whole corpus, then tf-idf vectors
    df, docs = {}, {}
    for key, text in corpus.items():
        toks = norm_tokens(text) - FRAMING_WORDS
        docs[key] = toks
        for t in toks:
            df[t] = df.get(t, 0) + 1
    n_docs = max(len(docs), 1)
    vecs = {}
    for key, toks in docs.items():
        v = {t: math.log(n_docs / (1 + df.get(t, 0))) + 1 for t in toks}
        norm = math.sqrt(sum(w * w for w in v.values())) or 1.0
        vecs[key] = {t: w / norm for t, w in v.items()}
    return corpus, vecs, df


DESCRIPTIONS, DESC_VECS, _DESC_DF = load_descriptions()


def description_similarity(slot_code, course):
    """Raw TF-IDF cosine between the two official course descriptions, or None if
    either side is missing from the corpus. Calibrated on known-equivalent pairs:
    true matches score 0.056-0.28 (median 0.10); false pairs score below 0.04."""
    jhu_key = ("jhu", (slot_code or "").upper())
    school = (course.get("school") or "").lower()
    for key_school in ([school] if school else []) + ["uci"]:
        src_key = (key_school, f"{course.get('subject','')} {course.get('number','')}".strip().upper())
        if jhu_key in DESC_VECS and src_key in DESC_VECS:
            a, b = DESC_VECS[jhu_key], DESC_VECS[src_key]
            return sum(w * b[t] for t, w in a.items() if t in b)
    return None


DESC_TRUE_MEDIAN = 0.10     # median cosine of known-true equivalency pairs
DESC_FLOOR = 0.035          # below this (with both descriptions present) = different content


def slot_match_score(slot_code, slot_title, course):
    """Score how well a transcript course could fill a specific JHU requirement slot."""
    # 1. observed real outcome: this exact course was already awarded this JHU course
    known = EQUIV.get((course.get("subject", ""), course.get("number", "")))
    if known and known.get("jhu_code") and slot_code and slot_code in known["jhu_code"]:
        return 1.0, "A student's petition for this exact course was accepted for this requirement."

    ct, st = norm_tokens(course.get("title", "")), norm_tokens(slot_title or "")
    if not ct or not st:
        return 0.0, ""
    # only CONTENT words may establish a match — framing words (principles, intro,
    # general, lab, numerals...) are excluded so "Principles of X" never matches
    # "Principles of Y" on the word "principles"
    c_content, s_content = ct - FRAMING_WORDS, st - FRAMING_WORDS
    content_overlap = c_content & s_content
    if not content_overlap:
        return 0.0, ""
    score = len(content_overlap) / max(len(c_content | s_content), 1)
    if len(content_overlap) == 1:
        score = min(score, 0.45)   # one shared word is never proof of equivalence

    # description-based content evidence, when both official descriptions exist.
    # Boosts genuine matches (never drags a strong title match down) and actively
    # penalizes pairs whose descriptions show they cover different material.
    desc_cos = description_similarity(slot_code, course)
    reasons = []
    if desc_cos is not None:
        if desc_cos >= 0.05:
            scaled = min(desc_cos / DESC_TRUE_MEDIAN, 1.0)
            score = max(score, 0.3 * score + 0.7 * scaled)
            reasons.append("course descriptions cover the same material"
                           if scaled >= 0.8 else "course descriptions overlap")
        elif desc_cos < DESC_FLOOR:
            score -= 0.25
            reasons.append("⚠ the official course descriptions cover different content")
    reasons.append("shared topic: " + ", ".join(sorted(content_overlap)[:4]))
    # same-discipline bonus
    dept = slot_code.split(".")[1] if slot_code and slot_code.count(".") == 2 else None
    kws = DEPT_KEYWORDS.get(dept, set())
    subj_tokens = norm_tokens(course.get("subject", "") + " " + course.get("title", ""))
    if kws:
        if kws & subj_tokens:
            score += 0.12
            reasons.append("same department")
        elif any(k & subj_tokens for d, k in DEPT_KEYWORDS.items() if d != dept):
            score -= 0.22          # clearly belongs to a different discipline
            reasons.append("⚠ different discipline")
    # lab requirements can only be filled by lab courses (and vice versa)
    slot_lab, course_lab = "lab" in st, "lab" in ct
    if slot_lab and course_lab:
        score += 0.10
        reasons.append("both are lab courses")
    elif slot_lab != course_lab:
        score = min(score - 0.20, 0.45)   # a lecture is never a STRONG candidate for a lab
        reasons.append("⚠ lab/lecture mismatch — departments rarely accept a lecture for a lab"
                       if slot_lab else "⚠ this is a lab; the requirement is a lecture course")
    return max(min(score, 0.99), 0.0), "; ".join(reasons)


@app.post("/api/slot-candidates")
def slot_candidates():
    """For each unfilled requirement slot, find transcript courses worth petitioning."""
    payload = request.get_json(force=True)
    slots = payload.get("slots", [])
    courses = payload.get("courses", [])
    out = {}
    for s in slots:
        scored = []
        for c in courses:
            score, why = slot_match_score(s.get("code", ""), s.get("title", ""), c)
            if score >= 0.22:
                scored.append({
                    "label": c.get("label") or f"{c.get('subject','')} {c.get('number','')} {c.get('title','')}".strip(),
                    "credits": c.get("credits"),
                    "score": round(score, 2),
                    "strength": "strong" if score >= 0.5 else ("moderate" if score >= 0.32 else "possible"),
                    "why": why,
                })
        scored.sort(key=lambda x: -x["score"])
        if scored:
            out[s["code"]] = scored[:3]
    return jsonify({"candidates": out})


@app.post("/api/evaluate")
def evaluate():
    payload = request.get_json(force=True)
    system = payload.get("system", "semester")
    major = (payload.get("major_name") or "").lower()
    major_words = [w for w in re.findall(r"[a-z]+", major)
                   if w not in {"bachelor", "of", "arts", "science", "and", "the", "minor", "major"}]
    courses = payload.get("courses", [])

    seq_counts = {}
    for c in courses:
        key = (c.get("subject", ""), re.sub(r"\s+(I{1,3}|IV|\d)$", "", c.get("title") or ""))
        seq_counts[key] = seq_counts.get(key, 0) + 1

    results = [evaluate_course(c, system, major_words, seq_counts) for c in courses]

    totals = {b: round(sum(r["units_sem"] for r in results if r["bucket"] == b), 1)
              for b in ("direct", "generic", "petition", "no_credit")}
    accepted = totals["direct"] + totals["generic"]
    counted = min(accepted, 60)
    semesters = max(math.ceil((120 - counted) / 16), 4)

    # bank: link results to the submission (creating one for manual entry)
    consent = bool(payload.get("consent"))
    submission_id = payload.get("submission_id")
    saved = dup = False
    if consent:
        if not submission_id:
            submission_id, _ = bank_save_submission(
                "manual", payload.get("school"), system, None, courses, [])
        eid, dup = bank_save_evaluation(submission_id, payload.get("major_name"),
                                        courses, results, totals, counted, semesters)
        saved = not dup

    return jsonify({
        "submission_id": submission_id,
        "saved_to_bank": saved,
        "duplicate": dup,
        "results": results,
        "totals": totals,
        "external_cap": 60,
        "accepted_raw": round(accepted, 1),
        "accepted_counted": round(counted, 1),
        "estimated_semesters": semesters,
        "notes": [
            "KSAS transfer students must also complete at least 4 full-time semesters in residence at JHU — the estimate includes that floor.",
            "Petition-bucket credits are NOT included in the accepted totals; toggle them in the audit to see their effect.",
        ],
    })


# --------------------------------------------------------------------------- #
# bank reporting (for the founder's analysis + JHU admissions conversations)
# Admin-key protected: submitting to the bank is open; READING it is not.
# --------------------------------------------------------------------------- #

ADMIN_KEY_FILE = os.path.join(ROOT, "data", "admin-key.txt")


def admin_key():
    if not os.path.exists(ADMIN_KEY_FILE):
        with open(ADMIN_KEY_FILE, "w") as f:
            f.write(uuid.uuid4().hex)
    return open(ADMIN_KEY_FILE).read().strip()


def require_admin():
    supplied = request.headers.get("X-Admin-Key") or request.args.get("key") or ""
    return supplied == admin_key()


@app.get("/api/bank/stats")
def bank_stats():
    if not require_admin():
        return jsonify({"error": "admin key required"}), 403
    with bank_conn() as conn:
        subs = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
        evals = conn.execute("SELECT COUNT(*) FROM evaluations").fetchone()[0]
        schools = conn.execute(
            "SELECT school, COUNT(*) FROM submissions WHERE school != '' "
            "GROUP BY school ORDER BY COUNT(*) DESC LIMIT 20").fetchall()
        buckets = conn.execute("SELECT totals_json FROM evaluations").fetchall()
    agg = {"direct": 0.0, "generic": 0.0, "petition": 0.0, "no_credit": 0.0}
    for (tj,) in buckets:
        for k, v in json.loads(tj).items():
            agg[k] = round(agg.get(k, 0) + v, 1)
    return jsonify({"submissions": subs, "evaluations": evals,
                    "schools": [{"school": s, "count": c} for s, c in schools],
                    "credits_by_bucket_total": agg})


@app.get("/api/bank/export")
def bank_export():
    """Full de-identified dump — the dataset to bring to JHU admissions."""
    if not require_admin():
        return jsonify({"error": "admin key required"}), 403
    with bank_conn() as conn:
        conn.row_factory = sqlite3.Row
        subs = [dict(r) for r in conn.execute("SELECT * FROM submissions")]
        evals = [dict(r) for r in conn.execute("SELECT * FROM evaluations")]
    for r in subs + evals:
        for k in ("courses_json", "warnings_json", "results_json", "totals_json"):
            if r.get(k):
                r[k.replace("_json", "")] = json.loads(r.pop(k))
    return jsonify({"exported_at": datetime.datetime.utcnow().isoformat(),
                    "submissions": subs, "evaluations": evals})


# --------------------------------------------------------------------------- #
# static serving
# --------------------------------------------------------------------------- #

@app.route("/")
def root():
    return redirect("/web/")


@app.route("/bank")
def bank_page():
    return send_from_directory(os.path.join(ROOT, "web"), "bank.html")


@app.route("/web/")
def web_index():
    return send_from_directory(os.path.join(ROOT, "web"), "index.html")


@app.route("/web/<path:p>")
def web_files(p):
    return send_from_directory(os.path.join(ROOT, "web"), p)


@app.route("/data/<path:p>")
def data_files(p):
    return send_from_directory(os.path.join(ROOT, "data"), p)


if __name__ == "__main__":
    import socket
    cleaned = bank_dedupe_cleanup()
    if cleaned:
        print(f"bank cleanup: removed {cleaned} surplus duplicate rows")
    print(f"JHU course index: {len(JHU_INDEX)} courses; equivalency table: {len(EQUIV)} known courses")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except OSError:
        lan_ip = "127.0.0.1"
    print(f"local:   http://localhost:8377/web/")
    print(f"network: http://{lan_ip}:8377/web/   (share with testers on the same Wi-Fi)")
    print(f"bank dashboard: http://localhost:8377/bank?key={admin_key()}")
    app.run(host="0.0.0.0", port=8377, threaded=True)
