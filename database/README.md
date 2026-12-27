# Database

Default zero-setup mode uses SQLite (stdlib) at `backend/neuron.db`, created
automatically with users, notebooks, versions and comments tables.
For a larger deployment, point the service at PostgreSQL by replacing the
SQLite layer in `backend/app/main.py` (the schema is intentionally small and
documented there); Redis can be added for shared session/queue state when
running multiple backend replicas. Neither is required locally, and this
project does not claim they are active in the default mode.
