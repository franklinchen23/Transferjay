# Deploying TransferJay to a public URL

The app is one Flask server (`server.py`) + static files + data folders. The bank
(SQLite + uploaded PDFs) REQUIRES persistent disk — that rules out serverless
hosts (Vercel/Netlify) and any free tier with an ephemeral filesystem.

## Recommended: PythonAnywhere (free, persistent disk, student-friendly)

Gives you `https://<yourname>.pythonanywhere.com` in ~30 minutes, disk persists,
$0. Steps (you do these — they need your account):

1. Sign up at pythonanywhere.com (free "Beginner" plan).
2. Open a Bash console there and upload the project:
   - Easiest: push this folder to a GitHub repo first (see "Git" below), then
     `git clone https://github.com/<you>/transferjay.git` in the console.
3. `pip install --user -r transferjay/requirements.txt`
4. Web tab → Add a new web app → Manual configuration → Python 3.x.
   - In the WSGI configuration file, replace the contents with:
     ```python
     import sys
     sys.path.insert(0, "/home/<yourname>/transferjay")
     from server import app as application
     ```
   - Static files mapping (faster than Flask serving them):
     URL `/web/` → Directory `/home/<yourname>/transferjay/web/`
5. Reload the web app. Your public URL works immediately with HTTPS.
6. Your admin key is created server-side on first bank access:
   `cat ~/transferjay/data/admin-key.txt` in a console. Bank dashboard:
   `https://<yourname>.pythonanywhere.com/bank?key=<that key>`

Free-tier limits that matter: modest CPU quota (fine at pilot scale), one web
app, and outbound internet is whitelist-only (affects only the optional AI
extraction fallback — the parsers and matching all run locally).

## Alternative: Render.com (nicer ops, ~$7/mo for the disk)

1. Push to GitHub → render.com → New Web Service → connect the repo.
2. Build: `pip install -r requirements.txt` · Start: `gunicorn server:app`
   (add `gunicorn` to requirements.txt for this host).
3. Add a Persistent Disk (1 GB) mounted at `/opt/render/project/src/data`.
4. Custom domain + automatic HTTPS supported on the paid tier.

## Git (both routes assume a GitHub repo)

```bash
git init
git add .
git commit -m "TransferJay v0"
```

`.gitignore` already excludes `data/bank.db`, `data/bank/`, and
`data/admin-key.txt` — collected student data and credentials must NEVER be
pushed to GitHub. Check `git status` before the first push and confirm none of
those paths appear.

## Free custom domain (student route)

The GitHub Student Developer Pack (education.github.com/pack) includes a free
`.me` domain (Namecheap) for a year plus hosting credits — `transferjay.me`
style. Point it at the host via CNAME; both hosts above document this.

## Before you share the URL widely (not needed for a friends pilot)

- The consent notice is in the UI, but write a short standalone privacy page
  (what's stored, that names aren't, how to request deletion) and link it in
  the footer — you'll want it for the JHU admissions conversation anyway.
- Watch `/bank` stats for junk/abuse submissions; the 10 MB upload cap and
  dedup already blunt the obvious ones.
- The dev server (`python server.py`) is fine locally; hosts run the app under
  a production WSGI server automatically (uWSGI/gunicorn) — no code change.
- Back up `data/bank.db` + `data/bank/pdfs/` periodically (it's your dataset!).
