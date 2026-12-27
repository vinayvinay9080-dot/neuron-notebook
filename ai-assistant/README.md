# AI Assistant module

The AI assistant lives in `backend/app/ai.py`.

- If `AI_API_KEY` is configured, requests go to an OpenAI-compatible
  `/chat/completions` endpoint (`AI_BASE_URL`, `AI_MODEL`).
- Without a key, a clearly labelled local rule-based fallback generates
  starter code, explanations and debugging hints. It never claims to be a
  large language model.
- Suggestions are returned to the UI and are only applied when the user
  clicks **Apply** — user code is never silently overwritten.
