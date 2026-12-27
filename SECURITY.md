# Security

NEURON NOTEBOOK executes Python code. **Never expose an unrestricted
execution service to the public internet.**

- Run public deployments behind authentication, HTTPS and a reverse proxy.
- Kernel workers are separate subprocesses with timeouts, but they are not a
  substitute for container/VM isolation in multi-tenant hosting.
- Package installation is disabled by default (`ALLOW_PACKAGE_INSTALL=false`).
- The terminal only allows a small command allowlist.
- Set a long random `JWT_SECRET` and restrict `CORS_ORIGINS` in production.
- Report security issues privately to the repository owner, Vinay.
