import hashlib, json, os, sqlite3, threading, time, datetime as dt
from pathlib import Path
from flask import Flask, jsonify, request, render_template, abort, send_from_directory
import pipeline

ROOT = Path(__file__).parent
DB = os.getenv("DB_PATH", str(ROOT / "runs.db"))
SAMPLES = ROOT / "samples"
DELAY = float(os.getenv("STAGE_DELAY", "0.6"))      # pacing so each stage is visible on screen
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "100"))  # protects your API bill on a public link
STAGES = ["receive", "extract", "validate", "vendor", "duplicate", "match", "amount", "decide"]
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
lock = threading.Lock()   # one decision at a time, so two uploads cannot both use the same PO balance

def db():
    c = sqlite3.connect(DB, timeout=10); c.row_factory = sqlite3.Row
    return c

with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, created TEXT, file TEXT, hash TEXT,"
              " state TEXT, status TEXT, po TEXT, amount REAL, vendor TEXT, number TEXT, date TEXT, body TEXT)")
    c.execute("UPDATE runs SET state='done', status='ERROR' WHERE state='running'")

def save(rid, body, **cols):
    cols["body"] = json.dumps(body)
    with db() as c:
        c.execute(f"UPDATE runs SET {','.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), rid))

def history():
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM runs WHERE state='done'")]

def process(rid, pdf, file_hash):
    body = {"stages": {}, "checks": [], "invoice": None, "summary": "", "message": "", "audit": []}
    def stage(name, verdict, detail):
        body["stages"][name] = {"verdict": verdict, "detail": detail}
        save(rid, body); time.sleep(DELAY)
    try:
        stage("receive", "APPROVE", f"{len(pdf) // 1024 or 1} KB PDF received")
        use_ai = bool(os.getenv("GEMINI_API_KEY"))
        body["extractor"] = pipeline.MODEL if use_ai else "basic text reader (no API key)"
        body["stages"]["extract"] = {"verdict": "RUNNING", "detail": "Reading with " + body["extractor"]}
        save(rid, body)
        inv = (pipeline.extract_gemini if use_ai else pipeline.extract_basic)(pdf)
        body["invoice"] = inv
        stage("extract", "APPROVE", inv.get("reading_notes") or "Fields read from the PDF")
        with lock:
            checks, out = pipeline.decide(inv, file_hash, history())
            body.update(checks=checks, summary=out["summary"], message=out["message"])
            save(rid, body, status=out["status"], po=out["po"], amount=out["amount"], vendor=out["vendor"],
                 number=inv.get("invoice_number"), date=inv.get("invoice_date"), state="running")
            for name in STAGES[2:-1]:
                found = [c for c in checks if c["stage"] == name]
                worst = max((c["verdict"] for c in found), key=pipeline.RANK.get, default="SKIPPED")
                body["stages"][name] = {"verdict": worst, "detail": "; ".join(c["why"] for c in found) or "Not applicable"}
            body["stages"]["decide"] = {"verdict": out["status"], "detail": out["summary"]}
            save(rid, body, state="done")
    except Exception as e:
        app.logger.exception("run %s failed", rid)
        body["summary"] = f"Processing failed: {type(e).__name__}. No decision was made; please retry."
        body["stages"]["decide"] = {"verdict": "ERROR", "detail": body["summary"]}
        save(rid, body, state="done", status="ERROR")

def start(filename, pdf):
    if not pdf.startswith(b"%PDF"):
        abort(400, "Please upload a PDF file")
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    file_hash = hashlib.sha256(pdf).hexdigest()
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM runs WHERE created LIKE ?", (now.strftime("%Y-%m-%d") + "%",)).fetchone()[0] >= DAILY_LIMIT:
            abort(429, "Daily run limit reached")
        rid = c.execute("INSERT INTO runs(created,file,hash,state,body) VALUES(?,?,?,'running','{}')",
                        (now.strftime("%Y-%m-%d %H:%M:%S"), filename[:80], file_hash)).lastrowid
    threading.Thread(target=process, args=(rid, pdf, file_hash), daemon=True).start()
    return jsonify(id=rid)

@app.get("/")
def home():
    return render_template("index.html", stages=STAGES,
                           samples=sorted(p.name for p in SAMPLES.glob("*.pdf")))

@app.post("/api/upload")
def upload():
    f = request.files.get("invoice") or abort(400, "No file")
    return start(f.filename, f.read())

@app.post("/api/sample/<name>")
def sample(name):
    if name not in {p.name for p in SAMPLES.glob("*.pdf")}: abort(404)
    return start(name, (SAMPLES / name).read_bytes())

@app.get("/samples/<name>")
def view_sample(name):
    return send_from_directory(SAMPLES, name)

def as_json(r):
    d = dict(r); d.update(json.loads(d.pop("body"))); return d

@app.get("/api/runs")
def runs():
    with db() as c:
        return jsonify([as_json(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 100")])

@app.get("/api/runs/<int:rid>")
def run(rid):
    with db() as c:
        r = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
    return jsonify(as_json(r)) if r else abort(404)

@app.post("/api/runs/<int:rid>/review/<action>")
def review(rid, action):
    """Human decision on a REVIEW run. Approving it uses up PO balance."""
    if action not in ("APPROVE", "REJECT"): abort(400)
    with lock, db() as c:
        r = c.execute("SELECT * FROM runs WHERE id=? AND status='REVIEW' AND state='done'", (rid,)).fetchone()
        if not r: abort(409, "This run is not waiting for review")
        body = json.loads(r["body"])
        body["audit"].append(f"Reviewer chose {action} (system said REVIEW)")
        body["message"] = ""
        c.execute("UPDATE runs SET status=?, body=? WHERE id=?", (action, json.dumps(body), rid))
    return jsonify(ok=True)

@app.post("/api/reset")
def reset():
    with lock, db() as c:
        c.execute("DELETE FROM runs WHERE state='done'")
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(port=int(os.getenv("PORT", "5000")), threaded=True)
