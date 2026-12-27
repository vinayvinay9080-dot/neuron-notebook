# 🧠 NEURON NOTEBOOK

![NEURON NOTEBOOK banner](assets/banner.svg)

## 👑 Built by Vinay 👑

**Code. Compute. Visualize. Collaborate.**

NEURON NOTEBOOK is an intelligent Python development environment by **Vinay**,
inspired by Jupyter Notebook, Google Colab and VS Code: a real notebook
editor with persistent Python kernel sessions, rich outputs, `.ipynb`
compatibility, a data-science workspace, an ML lab, an AI assistant and
collaboration presence/comments.

> ⚠️ This app executes Python code. Run it locally or on a trusted server.
> Never expose an unrestricted execution service to the public internet —
> see [SECURITY.md](SECURITY.md).

## Implemented and tested

- **Notebook editor** — multiple tabs; Python/markdown/raw cells;
  add/delete/duplicate/copy-paste/move/drag-and-drop cells; run cell, run
  all, run above/below, run + insert; restart/interrupt kernel; clear
  outputs; collapse cells/outputs; execution count, status and time;
  undo/redo; autosave + manual save; version snapshots with restore;
  search; dark/light themes; font-size control; Ctrl/Cmd+Enter to run.
- **Code editor** — built-in editor with line numbers, Tab indentation and
  monospace styling. (Monaco was evaluated; the bundled editor keeps the
  app dependency-light and fully offline. Swapping in Monaco is a contained
  frontend change.)
- **Real Python execution** — FastAPI backend with one subprocess kernel
  worker per session: variables persist between cells, stdout/stderr,
  last-expression results, tracebacks, timeouts, interrupt, restart,
  shutdown, multiple independent sessions, per-session execution lock,
  variable explorer. `display()`, `display_table()`, `display_json()`,
  `display_html()` and `display_svg()` helpers produce rich outputs;
  matplotlib figures are captured as images when matplotlib is installed.
  NumPy/Pandas/Matplotlib work when installed in the kernel environment.
- **Jupyter compatibility** — validated `.ipynb` import/export preserving
  cells, types, sources and execution counts; export to `.py`, Markdown
  and HTML (print HTML to PDF from the browser).
- **Files** — upload/list/preview/download/rename/delete with extension
  allowlist and size limits; CSV/JSON/TXT/PY/IPYNB/image previews.
- **Data science workspace** — CSV analysis (missing values, duplicates,
  types, mean/min/max/stdev, correlations), preview table and charts.
- **ML lab** — train/test linear regression with MAE/RMSE/R² using the
  standard library. scikit-learn/TensorFlow/PyTorch are optional: install
  them in the kernel environment and use them from cells; they are not
  bundled or claimed as built-in.
- **AI assistant** — generate/explain/debug/document/test/chat. With
  `AI_API_KEY` it calls an OpenAI-compatible provider; without a key it
  uses a clearly labelled rule-based local fallback. Suggestions are only
  applied when you click **Apply as new cell** — code is never silently
  overwritten.
- **Collaboration** — WebSocket presence and live comment broadcast, plus
  persisted cell/notebook comments. This is not character-level
  operational-transform co-editing.
- **Terminal** — restricted allowlist (`ls`, `pwd`, `echo`, `date`,
  `whoami`, `python --version`, `pip list`) inside your upload workspace.
- **Packages** — list installed packages; installation only when the
  operator sets `ALLOW_PACKAGE_INSTALL=true` (safe default: off).
- **Accounts & security** — register/login, PBKDF2 password hashing,
  HS256 JWT sessions, per-user notebooks/files, rate limiting, security
  headers, CORS allowlist, upload validation.
- **Notebooks management** — favorites, duplicate, trash/restore, search.

## Optional / deployment-dependent (documented, not faked)

- External LLM quality depends on your `AI_API_KEY` provider.
- PostgreSQL/Redis for multi-replica deployment (default: SQLite).
- TensorFlow/PyTorch/scikit-learn if you install them in the kernel env.
- GitHub OAuth/repo sync, extension marketplace and presentation mode are
  roadmap items, not implemented in this version.
- CI is included as `docs/github-actions-ci.yml`; copy it to
  `.github/workflows/ci.yml` to activate GitHub Actions.

## Run locally

Backend (terminal 1):

```bash
cd neuron-notebook
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r requirements.txt
backend/.venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000
```

Frontend (terminal 2):

```bash
cd neuron-notebook/frontend
npm install
npm run dev
```

Open http://localhost:5173 and log in with the demo account:

- Email: `demo@neuron.ai`
- Password: `demo1234`

## Docker

```bash
docker compose up --build
```

Frontend: http://localhost:5173 · Backend: http://localhost:8000/docs

## Tests

```bash
backend/.venv/bin/pip install pytest httpx
backend/.venv/bin/python -m pytest tests -q
npm --prefix frontend run build
```

Tests cover auth, notebook CRUD/versions/export, kernel persistence,
rich display, variables, errors, timeout, restart, `.ipynb` import,
file upload validation, AI fallback, dataset analysis, ML training,
restricted terminal and comments.

## Project structure

```
frontend/          React + TypeScript + Vite UI
backend/           FastAPI app (auth, notebooks, kernels, files, AI, ML)
execution-engine/  persistent Python kernel worker
ai-assistant/      AI module notes
database/          storage notes (SQLite default)
notebooks/         sample .ipynb
tests/             pytest suite
docs/              architecture, API, CI template
docker/            frontend Dockerfile
assets/            banner
```

## Tech stack

React · TypeScript · Vite · Python · FastAPI · WebSockets · SQLite ·
subprocess kernel workers · Docker

## Author

**Vinay** — B.Tech CSE, CMR University, Bangalore.

## License

MIT — see [LICENSE](LICENSE).
