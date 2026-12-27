# Architecture — NEURON NOTEBOOK by Vinay

```
React + TypeScript UI  --REST/WebSocket-->  FastAPI backend
                                                |
                          +---------------------+---------------------+
                          |                     |                     |
                     SQLite store      Kernel subprocesses     AI provider /
                     (users, notebooks, (one process per       local fallback
                      versions, files)   session, JSON lines)
```

- Each kernel session is a separate Python subprocess
  (`execution-engine/kernel_worker.py`) with persistent globals, stdout/stderr
  capture, rich `display()` outputs, matplotlib figure capture, timeouts,
  interrupt (SIGINT) and restart.
- Collaboration uses WebSocket presence + comment broadcast; it is not
  character-level operational-transform co-editing.
- Optional integrations (documented, not faked): external LLM via
  `AI_API_KEY`, PostgreSQL/Redis for scaled deployment, TensorFlow/PyTorch
  if installed in the kernel environment, GitHub OAuth.
