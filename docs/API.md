# API

Base URL: `http://localhost:8000`. Auth: `Authorization: Bearer <JWT>`.
Demo login: `demo@neuron.ai` / `demo1234`.

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/me` |
| Notebooks | `GET/POST /api/notebooks`, `GET/PUT/DELETE /api/notebooks/{id}`, duplicate, favorite, restore, versions |
| Kernel | `POST /api/kernel/execute`, interrupt, restart, shutdown, variables, status |
| Files | `GET /api/files`, upload, preview, download, rename, delete |
| Jupyter | `POST /api/ipynb/import`, `GET /api/notebooks/{id}/export?format=ipynb|py|md|html` |
| Data/ML | `POST /api/dataset/analyze`, `POST /api/ml/train` |
| AI | `POST /api/ai/assist` |
| Terminal | `POST /api/terminal` (allowlist only) |
| Collaboration | comments REST + `WS /ws/notebooks/{id}` presence/comments |

Interactive docs: `http://localhost:8000/docs`.
