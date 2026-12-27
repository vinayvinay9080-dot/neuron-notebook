"""NEURON NOTEBOOK backend by Vinay.

FastAPI + SQLite (stdlib) + subprocess Python kernels.
PostgreSQL/Redis are documented optional deployment integrations; the
default zero-setup mode uses SQLite and in-process session management.
"""
import base64
import csv
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import shlex
import signal
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from .ai import assist

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("DATABASE_PATH", ROOT / "backend" / "neuron.db"))
UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", ROOT / "uploads"))
KERNEL_WORKER = ROOT / "execution-engine" / "kernel_worker.py"
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me-in-production")
EXEC_TIMEOUT = float(os.getenv("EXEC_TIMEOUT_SECONDS", "15"))
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
ALLOW_INSTALL = os.getenv("ALLOW_PACKAGE_INSTALL", "false").lower() == "true"
ALLOWED_EXT = {".csv", ".xlsx", ".json", ".txt", ".py", ".ipynb", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".md"}

app = FastAPI(title="NEURON NOTEBOOK by Vinay", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_rate = defaultdict(list)


@app.middleware("http")
async def security_and_rate(request: Request, call_next):
    now = time.time()
    key = request.client.host if request.client else "unknown"
    hits = [t for t in _rate[key] if now - t < 60]
    hits.append(now)
    _rate[key] = hits
    if len(hits) > 600:
        return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt), stored)


def make_token(user_id: int, email: str) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": user_id, "email": email, "exp": int(time.time()) + 7 * 86400}).encode()
    ).rstrip(b"=")
    sig = hmac.new(JWT_SECRET.encode(), header + b"." + payload, hashlib.sha256).digest()
    return (header + b"." + payload + b"." + base64.urlsafe_b64encode(sig).rstrip(b"=")).decode()


def current_user(authorization: str | None) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Login required")
    token = authorization[7:]
    try:
        header, payload, sig = token.split(".")
        expected = hmac.new(JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        given = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
        if not hmac.compare_digest(expected, given):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if data["exp"] < time.time():
            raise ValueError
    except Exception:
        raise HTTPException(401, "Invalid or expired token")
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (data["sub"],)).fetchone()
    if not user:
        raise HTTPException(401, "User not found")
    return user


SAMPLE_CELLS = [
    {"id": "c1", "type": "markdown", "source": "# Welcome to NEURON NOTEBOOK\n**Built by Vinay** — Code. Compute. Visualize. Collaborate.", "outputs": [], "execution_count": None},
    {"id": "c2", "type": "code", "source": "name = 'Vinay'\nprint(f'Hello from {name}')\n[x * x for x in range(6)]", "outputs": [], "execution_count": None},
    {"id": "c3", "type": "code", "source": "display_table([{'subject': 'Python', 'marks': 95}, {'subject': 'Maths', 'marks': 90}])", "outputs": [], "execution_count": None},
]


def init_db():
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
              id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, password TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS notebooks(
              id TEXT PRIMARY KEY, user_id INTEGER, title TEXT, cells TEXT,
              favorite INTEGER DEFAULT 0, trashed INTEGER DEFAULT 0,
              created_at REAL, updated_at REAL);
            CREATE TABLE IF NOT EXISTS versions(
              id TEXT PRIMARY KEY, notebook_id TEXT, label TEXT, cells TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS comments(
              id TEXT PRIMARY KEY, notebook_id TEXT, cell_id TEXT, author TEXT, text TEXT, created_at REAL);
            """
        )
        row = conn.execute("SELECT id FROM users WHERE email='demo@neuron.ai'").fetchone()
        if not row:
            cur = conn.execute(
                "INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)",
                ("Vinay", "demo@neuron.ai", hash_password("demo1234"), time.time()),
            )
            conn.execute(
                "INSERT INTO notebooks VALUES(?,?,?,?,0,0,?,?)",
                (str(uuid.uuid4()), cur.lastrowid, "Welcome to NEURON NOTEBOOK",
                 json.dumps(SAMPLE_CELLS), time.time(), time.time()),
            )


init_db()


class AuthIn(BaseModel):
    name: str = "Vinay"
    email: str
    password: str


class NotebookIn(BaseModel):
    title: str = "Untitled Notebook"
    cells: list = []


class ExecuteIn(BaseModel):
    session_id: str = "default"
    code: str
    timeout: float | None = None


class AIIn(BaseModel):
    action: str = "generate"
    prompt: str = ""
    code: str = ""


class TerminalIn(BaseModel):
    command: str


class CommentIn(BaseModel):
    cell_id: str = ""
    text: str


@app.get("/health")
def health():
    return {"status": "ok", "app": "NEURON NOTEBOOK", "built_by": "Vinay", "kernels": len(KERNELS)}


@app.post("/api/auth/register")
def register(body: AuthIn):
    if "@" not in body.email or len(body.password) < 6:
        raise HTTPException(422, "Valid email and password of 6+ characters required")
    try:
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)",
                (body.name, body.email.lower(), hash_password(body.password), time.time()),
            )
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email already registered")
    return {"token": make_token(uid, body.email.lower()), "user": {"id": uid, "name": body.name, "email": body.email.lower()}}


@app.post("/api/auth/login")
def login(body: AuthIn):
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    if not user or not check_password(body.password, user["password"]):
        raise HTTPException(401, "Invalid email or password")
    return {"token": make_token(user["id"], user["email"]),
            "user": {"id": user["id"], "name": user["name"], "email": user["email"]}}


@app.get("/api/me")
def me(authorization: str | None = Header(None)):
    user = current_user(authorization)
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


def notebook_dict(row):
    return {"id": row["id"], "title": row["title"], "cells": json.loads(row["cells"]),
            "favorite": bool(row["favorite"]), "trashed": bool(row["trashed"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def owned_notebook(user, notebook_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM notebooks WHERE id=? AND user_id=?", (notebook_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Notebook not found")
    return row


@app.get("/api/notebooks")
def list_notebooks(authorization: str | None = Header(None)):
    user = current_user(authorization)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM notebooks WHERE user_id=? ORDER BY updated_at DESC", (user["id"],)
        ).fetchall()
    return [notebook_dict(r) for r in rows]


@app.post("/api/notebooks")
def create_notebook(body: NotebookIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    nid = str(uuid.uuid4())
    cells = body.cells or [{"id": str(uuid.uuid4()), "type": "code", "source": "", "outputs": [], "execution_count": None}]
    with db() as conn:
        conn.execute("INSERT INTO notebooks VALUES(?,?,?,?,0,0,?,?)",
                     (nid, user["id"], body.title, json.dumps(cells), time.time(), time.time()))
    return notebook_dict(owned_notebook(user, nid))


@app.get("/api/notebooks/{notebook_id}")
def get_notebook(notebook_id: str, authorization: str | None = Header(None)):
    return notebook_dict(owned_notebook(current_user(authorization), notebook_id))


@app.put("/api/notebooks/{notebook_id}")
def save_notebook(notebook_id: str, body: NotebookIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    owned_notebook(user, notebook_id)
    with db() as conn:
        conn.execute("UPDATE notebooks SET title=?, cells=?, updated_at=? WHERE id=?",
                     (body.title, json.dumps(body.cells), time.time(), notebook_id))
    return notebook_dict(owned_notebook(user, notebook_id))


@app.delete("/api/notebooks/{notebook_id}")
def delete_notebook(notebook_id: str, permanent: bool = False, authorization: str | None = Header(None)):
    user = current_user(authorization)
    owned_notebook(user, notebook_id)
    with db() as conn:
        if permanent:
            conn.execute("DELETE FROM notebooks WHERE id=?", (notebook_id,))
        else:
            conn.execute("UPDATE notebooks SET trashed=1 WHERE id=?", (notebook_id,))
    return {"ok": True}


@app.post("/api/notebooks/{notebook_id}/restore")
def restore_notebook(notebook_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    owned_notebook(user, notebook_id)
    with db() as conn:
        conn.execute("UPDATE notebooks SET trashed=0 WHERE id=?", (notebook_id,))
    return {"ok": True}


@app.post("/api/notebooks/{notebook_id}/duplicate")
def duplicate_notebook(notebook_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    row = owned_notebook(user, notebook_id)
    nid = str(uuid.uuid4())
    with db() as conn:
        conn.execute("INSERT INTO notebooks VALUES(?,?,?,?,0,0,?,?)",
                     (nid, user["id"], row["title"] + " copy", row["cells"], time.time(), time.time()))
    return notebook_dict(owned_notebook(user, nid))


@app.post("/api/notebooks/{notebook_id}/favorite")
def favorite_notebook(notebook_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    row = owned_notebook(user, notebook_id)
    with db() as conn:
        conn.execute("UPDATE notebooks SET favorite=? WHERE id=?", (0 if row["favorite"] else 1, notebook_id))
    return notebook_dict(owned_notebook(user, notebook_id))


@app.post("/api/notebooks/{notebook_id}/versions")
def create_version(notebook_id: str, label: str = "Snapshot", authorization: str | None = Header(None)):
    user = current_user(authorization)
    row = owned_notebook(user, notebook_id)
    vid = str(uuid.uuid4())
    with db() as conn:
        conn.execute("INSERT INTO versions VALUES(?,?,?,?,?)", (vid, notebook_id, label, row["cells"], time.time()))
    return {"id": vid, "label": label}


@app.get("/api/notebooks/{notebook_id}/versions")
def list_versions(notebook_id: str, authorization: str | None = Header(None)):
    owned_notebook(current_user(authorization), notebook_id)
    with db() as conn:
        rows = conn.execute("SELECT id,label,created_at FROM versions WHERE notebook_id=? ORDER BY created_at DESC",
                            (notebook_id,)).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/notebooks/{notebook_id}/versions/{version_id}/restore")
def restore_version(notebook_id: str, version_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    owned_notebook(user, notebook_id)
    with db() as conn:
        version = conn.execute("SELECT * FROM versions WHERE id=? AND notebook_id=?",
                               (version_id, notebook_id)).fetchone()
        if not version:
            raise HTTPException(404, "Version not found")
        conn.execute("UPDATE notebooks SET cells=?, updated_at=? WHERE id=?",
                     (version["cells"], time.time(), notebook_id))
    return notebook_dict(owned_notebook(user, notebook_id))


# ---------------- Kernel sessions ----------------
class Kernel:
    def __init__(self):
        self.lock = threading.Lock()
        self.start()

    def start(self):
        self.proc = subprocess.Popen(
            [sys.executable, str(KERNEL_WORKER)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1,
        )
        self.started_at = time.time()
        self.executions = 0

    def request(self, payload: dict, timeout: float) -> dict:
        if self.proc.poll() is not None:
            self.start()
        req_id = str(uuid.uuid4())
        payload["id"] = req_id
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        result = {}

        def reader():
            line = self.proc.stdout.readline()
            if line:
                result.update(json.loads(line))

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            self.interrupt()
            thread.join(2)
            if thread.is_alive():
                self.restart()
                return {"status": "error", "stdout": "", "stderr": "", "result": None,
                        "outputs": [], "error": f"TimeoutError: execution exceeded {timeout}s; kernel restarted"}
            result.setdefault("error", f"TimeoutError: execution exceeded {timeout}s")
            result["status"] = "error"
        return result

    def execute(self, code: str, timeout: float) -> dict:
        with self.lock:
            started = time.time()
            response = self.request({"code": code}, timeout)
            self.executions += 1
            response["execution_count"] = self.executions
            response["duration_ms"] = round((time.time() - started) * 1000)
            return response

    def variables(self):
        with self.lock:
            return self.request({"type": "variables"}, 5).get("variables", [])

    def interrupt(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)

    def restart(self):
        if self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
        self.start()
        self.executions = 0

    def shutdown(self):
        if self.proc.poll() is None:
            self.proc.kill()


KERNELS: dict[str, Kernel] = {}
KERNELS_LOCK = threading.Lock()


def get_kernel(user_id: int, session_id: str) -> Kernel:
    key = f"{user_id}:{session_id}"
    with KERNELS_LOCK:
        if key not in KERNELS:
            KERNELS[key] = Kernel()
        return KERNELS[key]


@app.post("/api/kernel/execute")
def execute(body: ExecuteIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    timeout = min(max(body.timeout or EXEC_TIMEOUT, 1), 120)
    return get_kernel(user["id"], body.session_id).execute(body.code, timeout)


@app.post("/api/kernel/{session_id}/interrupt")
def interrupt(session_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    get_kernel(user["id"], session_id).interrupt()
    return {"ok": True, "status": "interrupt-sent"}


@app.post("/api/kernel/{session_id}/restart")
def restart(session_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    get_kernel(user["id"], session_id).restart()
    return {"ok": True, "status": "restarted"}


@app.delete("/api/kernel/{session_id}")
def shutdown(session_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    key = f"{user['id']}:{session_id}"
    with KERNELS_LOCK:
        kernel = KERNELS.pop(key, None)
    if kernel:
        kernel.shutdown()
    return {"ok": True, "status": "shutdown"}


@app.get("/api/kernel/{session_id}/variables")
def variables(session_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    return {"variables": get_kernel(user["id"], session_id).variables()}


@app.get("/api/kernel/{session_id}/status")
def kernel_status(session_id: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    kernel = get_kernel(user["id"], session_id)
    return {"running": kernel.proc.poll() is None, "executions": kernel.executions,
            "uptime_seconds": round(time.time() - kernel.started_at)}


@app.get("/api/packages")
def packages(authorization: str | None = Header(None)):
    current_user(authorization)
    import importlib.metadata as metadata

    items = sorted({d.metadata["Name"]: d.version for d in metadata.distributions() if d.metadata["Name"]}.items())
    return {"packages": [{"name": n, "version": v} for n, v in items[:300]],
            "install_enabled": ALLOW_INSTALL}


@app.post("/api/packages/install")
def install_package(body: TerminalIn, authorization: str | None = Header(None)):
    current_user(authorization)
    if not ALLOW_INSTALL:
        raise HTTPException(403, "Package installation is disabled. Set ALLOW_PACKAGE_INSTALL=true on a trusted/local deployment.")
    name = body.command.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.\-\[\],=<>!~ ]+", name):
        raise HTTPException(422, "Invalid package specification")
    proc = subprocess.run([sys.executable, "-m", "pip", "install", *shlex.split(name)],
                          capture_output=True, text=True, timeout=180)
    return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr)[-4000:]}


# ---------------- Files ----------------
def user_dir(user_id: int) -> Path:
    path = UPLOAD_ROOT / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_name(name: str) -> str:
    name = Path(name).name.strip()
    if not name or name in {".", ".."}:
        raise HTTPException(422, "Invalid file name")
    return name


@app.get("/api/files")
def list_files(authorization: str | None = Header(None)):
    user = current_user(authorization)
    return [{"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime}
            for p in sorted(user_dir(user["id"]).iterdir()) if p.is_file()]


@app.post("/api/files/upload")
async def upload_file(file: UploadFile = File(...), authorization: str | None = Header(None)):
    user = current_user(authorization)
    name = safe_name(file.filename or "upload")
    if Path(name).suffix.lower() not in ALLOWED_EXT:
        raise HTTPException(422, f"File type not allowed. Allowed: {sorted(ALLOWED_EXT)}")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large")
    (user_dir(user["id"]) / name).write_bytes(data)
    return {"name": name, "size": len(data)}


@app.get("/api/files/{name}/download")
def download_file(name: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    path = user_dir(user["id"]) / safe_name(name)
    if not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=path.name)


@app.get("/api/files/{name}/preview")
def preview_file(name: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    path = user_dir(user["id"]) / safe_name(name)
    if not path.exists():
        raise HTTPException(404, "File not found")
    suffix = path.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".svg"}:
        mime = "image/svg+xml" if suffix == ".svg" else f"image/{suffix[1:].replace('jpg', 'jpeg')}"
        return {"kind": "image", "data": f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()}
    text = path.read_text(errors="replace")[:200_000]
    if suffix == ".csv":
        rows = list(csv.reader(io.StringIO(text)))[:101]
        return {"kind": "csv", "rows": rows}
    return {"kind": "text", "data": text}


@app.delete("/api/files/{name}")
def delete_file(name: str, authorization: str | None = Header(None)):
    user = current_user(authorization)
    path = user_dir(user["id"]) / safe_name(name)
    if path.exists():
        path.unlink()
    return {"ok": True}


@app.post("/api/files/{name}/rename")
def rename_file(name: str, body: TerminalIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    src = user_dir(user["id"]) / safe_name(name)
    dst = user_dir(user["id"]) / safe_name(body.command)
    if not src.exists():
        raise HTTPException(404, "File not found")
    src.rename(dst)
    return {"name": dst.name}


# ---------------- Jupyter .ipynb ----------------
def validate_ipynb(data: dict) -> list:
    if not isinstance(data, dict) or "cells" not in data or not isinstance(data["cells"], list):
        raise HTTPException(422, "Invalid .ipynb: missing cells list")
    cells = []
    for cell in data["cells"]:
        ctype = cell.get("cell_type", "code")
        if ctype not in {"code", "markdown", "raw"}:
            ctype = "raw"
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        cells.append({"id": cell.get("id") or str(uuid.uuid4()), "type": ctype,
                      "source": source, "outputs": [], "execution_count": cell.get("execution_count")})
    return cells


def to_ipynb(title: str, cells: list) -> dict:
    return {
        "cells": [
            {"cell_type": c["type"], "id": c["id"], "metadata": {},
             "source": c["source"].splitlines(keepends=True),
             **({"execution_count": c.get("execution_count"), "outputs": []} if c["type"] == "code" else {})}
            for c in cells
        ],
        "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                     "language_info": {"name": "python"}, "title": title, "built_by": "Vinay"},
        "nbformat": 4, "nbformat_minor": 5,
    }


@app.post("/api/ipynb/import")
async def import_ipynb(file: UploadFile = File(...), authorization: str | None = Header(None)):
    user = current_user(authorization)
    try:
        data = json.loads((await file.read()).decode())
    except Exception:
        raise HTTPException(422, "File is not valid notebook JSON")
    cells = validate_ipynb(data)
    title = Path(file.filename or "Imported Notebook").stem
    nid = str(uuid.uuid4())
    with db() as conn:
        conn.execute("INSERT INTO notebooks VALUES(?,?,?,?,0,0,?,?)",
                     (nid, user["id"], title, json.dumps(cells), time.time(), time.time()))
    return notebook_dict(owned_notebook(user, nid))


@app.get("/api/notebooks/{notebook_id}/export")
def export_notebook(notebook_id: str, format: str = "ipynb", authorization: str | None = Header(None)):
    row = owned_notebook(current_user(authorization), notebook_id)
    cells = json.loads(row["cells"])
    title = row["title"]
    if format == "ipynb":
        return JSONResponse(to_ipynb(title, cells),
                            headers={"Content-Disposition": f'attachment; filename="{title}.ipynb"'})
    if format == "py":
        text = "\n\n".join(c["source"] if c["type"] == "code" else "\n".join("# " + l for l in c["source"].splitlines()) for c in cells)
        return PlainTextResponse(text, headers={"Content-Disposition": f'attachment; filename="{title}.py"'})
    if format == "md":
        text = "\n\n".join(c["source"] if c["type"] != "code" else f"```python\n{c['source']}\n```" for c in cells)
        return PlainTextResponse(text, headers={"Content-Disposition": f'attachment; filename="{title}.md"'})
    if format == "html":
        import html as html_mod
        body = "".join(
            f"<section><pre>{html_mod.escape(c['source'])}</pre></section>" if c["type"] == "code"
            else f"<section>{html_mod.escape(c['source'])}</section>" for c in cells)
        page = f"<!doctype html><html><head><meta charset='utf-8'><title>{html_mod.escape(title)}</title></head><body><h1>{html_mod.escape(title)}</h1><p>Built by Vinay</p>{body}</body></html>"
        return PlainTextResponse(page, media_type="text/html",
                                 headers={"Content-Disposition": f'attachment; filename="{title}.html"'})
    raise HTTPException(422, "format must be ipynb, py, md or html (PDF: print the HTML export)")


# ---------------- Dataset + ML ----------------
def parse_csv(text: str):
    rows = list(csv.DictReader(io.StringIO(text)))
    columns = list(rows[0].keys()) if rows else []
    return columns, rows


def numeric(values):
    out = []
    for value in values:
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            pass
    return out


@app.post("/api/dataset/analyze")
def analyze_dataset(body: TerminalIn, authorization: str | None = Header(None)):
    current_user(authorization)
    columns, rows = parse_csv(body.command)
    if not rows:
        raise HTTPException(422, "CSV has no data rows")
    stats = {}
    for col in columns:
        values = [r[col] for r in rows]
        nums = numeric(values)
        stats[col] = {
            "missing": sum(1 for v in values if v in (None, "")),
            "unique": len(set(values)),
            "type": "numeric" if len(nums) >= max(1, len(values) * 0.8) else "text",
            "mean": statistics.mean(nums) if nums else None,
            "min": min(nums) if nums else None,
            "max": max(nums) if nums else None,
            "stdev": statistics.pstdev(nums) if len(nums) > 1 else None,
        }
    correlations = {}
    numeric_cols = [c for c in columns if stats[c]["type"] == "numeric"]
    for i, a in enumerate(numeric_cols):
        for b in numeric_cols[i + 1:]:
            pairs = [(float(r[a]), float(r[b])) for r in rows
                     if r[a] not in (None, "") and r[b] not in (None, "")]
            if len(pairs) > 2:
                xs, ys = zip(*pairs)
                if statistics.pstdev(xs) and statistics.pstdev(ys):
                    correlations[f"{a} vs {b}"] = statistics.correlation(xs, ys)
    duplicates = len(rows) - len({tuple(r[c] for c in columns) for r in rows})
    return {"rows": len(rows), "columns": columns, "stats": stats,
            "duplicates": duplicates, "correlations": correlations,
            "preview": rows[:20]}


@app.post("/api/ml/train")
def train_ml(body: dict, authorization: str | None = Header(None)):
    """Simple linear-regression lab (stdlib). sklearn/TensorFlow optional."""
    current_user(authorization)
    columns, rows = parse_csv(body.get("csv", ""))
    feature, target = body.get("feature"), body.get("target")
    if feature not in columns or target not in columns:
        raise HTTPException(422, "Choose valid feature and target columns")
    pairs = [(float(r[feature]), float(r[target])) for r in rows
             if r[feature] not in (None, "") and r[target] not in (None, "")]
    if len(pairs) < 4:
        raise HTTPException(422, "Need at least 4 numeric rows")
    split = max(1, int(len(pairs) * 0.8))
    train, test = pairs[:split], pairs[split:] or pairs[-1:]
    xs, ys = zip(*train)
    mx, my = statistics.mean(xs), statistics.mean(ys)
    denom = sum((x - mx) ** 2 for x in xs) or 1
    slope = sum((x - mx) * (y - my) for x, y in train) / denom
    intercept = my - slope * mx
    errors = [abs((slope * x + intercept) - y) for x, y in test]
    ss_res = sum(((slope * x + intercept) - y) ** 2 for x, y in test)
    y_mean = statistics.mean([y for _, y in test])
    ss_tot = sum((y - y_mean) ** 2 for _, y in test) or 1
    return {"model": "linear-regression (stdlib)", "feature": feature, "target": target,
            "slope": slope, "intercept": intercept, "train_rows": len(train),
            "test_rows": len(test), "mae": statistics.mean(errors),
            "rmse": math.sqrt(ss_res / len(test)), "r2": 1 - ss_res / ss_tot}


# ---------------- AI / terminal / comments / collaboration ----------------
@app.post("/api/ai/assist")
def ai_assist(body: AIIn, authorization: str | None = Header(None)):
    current_user(authorization)
    return assist(body.action, body.prompt, body.code)


TERMINAL_ALLOW = {"pwd", "ls", "echo", "whoami", "date", "python", "python3", "pip"}


@app.post("/api/terminal")
def terminal(body: TerminalIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    parts = shlex.split(body.command)
    if not parts or parts[0] not in TERMINAL_ALLOW:
        raise HTTPException(403, f"Restricted terminal. Allowed: {sorted(TERMINAL_ALLOW)}")
    if parts[0] in {"python", "python3"} and parts[1:] not in (["--version"], ["-V"]):
        raise HTTPException(403, "Use notebook cells for Python execution; terminal allows python --version")
    if parts[0] == "pip" and parts[1:] != ["list"]:
        raise HTTPException(403, "Terminal allows pip list only; use Packages panel for installs")
    proc = subprocess.run(parts, cwd=user_dir(user["id"]), capture_output=True, text=True, timeout=15)
    return {"output": proc.stdout + proc.stderr, "returncode": proc.returncode}


@app.get("/api/notebooks/{notebook_id}/comments")
def list_comments(notebook_id: str, authorization: str | None = Header(None)):
    owned_notebook(current_user(authorization), notebook_id)
    with db() as conn:
        rows = conn.execute("SELECT * FROM comments WHERE notebook_id=? ORDER BY created_at", (notebook_id,)).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/notebooks/{notebook_id}/comments")
def add_comment(notebook_id: str, body: CommentIn, authorization: str | None = Header(None)):
    user = current_user(authorization)
    owned_notebook(user, notebook_id)
    cid = str(uuid.uuid4())
    with db() as conn:
        conn.execute("INSERT INTO comments VALUES(?,?,?,?,?,?)",
                     (cid, notebook_id, body.cell_id, user["name"], body.text, time.time()))
    return {"id": cid, "author": user["name"], "text": body.text, "cell_id": body.cell_id}


ROOMS: dict[str, set[WebSocket]] = defaultdict(set)


@app.websocket("/ws/notebooks/{notebook_id}")
async def collaborate(websocket: WebSocket, notebook_id: str, name: str = "Vinay"):
    await websocket.accept()
    ROOMS[notebook_id].add(websocket)
    async def broadcast(message):
        for peer in list(ROOMS[notebook_id]):
            try:
                await peer.send_json(message)
            except Exception:
                ROOMS[notebook_id].discard(peer)
    await broadcast({"type": "presence", "users": len(ROOMS[notebook_id]), "joined": name})
    try:
        while True:
            message = await websocket.receive_json()
            message["from"] = name
            await broadcast(message)
    except WebSocketDisconnect:
        ROOMS[notebook_id].discard(websocket)
        await broadcast({"type": "presence", "users": len(ROOMS[notebook_id]), "left": name})
