import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATABASE_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def auth():
    response = client.post("/api/auth/login", json={"email": "demo@neuron.ai", "password": "demo1234"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_health_and_auth():
    assert client.get("/health").json()["built_by"] == "Vinay"
    assert client.get("/api/notebooks").status_code == 401
    assert client.post("/api/auth/login", json={"email": "demo@neuron.ai", "password": "wrong"}).status_code == 401
    headers = auth()
    assert client.get("/api/me", headers=headers).json()["name"] == "Vinay"


def test_notebook_crud_version_and_export():
    headers = auth()
    nb = client.post("/api/notebooks", headers=headers, json={
        "title": "Test NB",
        "cells": [{"id": "a", "type": "code", "source": "print(1)", "outputs": [], "execution_count": None}],
    }).json()
    assert nb["title"] == "Test NB"
    saved = client.put(f"/api/notebooks/{nb['id']}", headers=headers, json={
        "title": "Test NB 2",
        "cells": [{"id": "a", "type": "markdown", "source": "# Hi", "outputs": [], "execution_count": None}],
    }).json()
    assert saved["title"] == "Test NB 2"
    version = client.post(f"/api/notebooks/{nb['id']}/versions?label=v1", headers=headers).json()
    assert client.get(f"/api/notebooks/{nb['id']}/versions", headers=headers).json()[0]["id"] == version["id"]
    ipynb = client.get(f"/api/notebooks/{nb['id']}/export?format=ipynb", headers=headers).json()
    assert ipynb["nbformat"] == 4 and ipynb["metadata"]["built_by"] == "Vinay"
    assert "# Hi" in client.get(f"/api/notebooks/{nb['id']}/export?format=md", headers=headers).text


def test_kernel_persistence_error_variables_and_restart():
    headers = auth()
    first = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "test", "code": "x = 41\nprint('hello')",
    }).json()
    assert first["status"] == "ok" and "hello" in first["stdout"]
    second = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "test", "code": "x + 1",
    }).json()
    assert second["result"] == "42"
    rich = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "test", "code": "display_table([{'a': 1}])",
    }).json()
    assert rich["outputs"][0]["kind"] == "table"
    variables = client.get("/api/kernel/test/variables", headers=headers).json()["variables"]
    assert any(v["name"] == "x" and v["value"] == "41" for v in variables)
    error = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "test", "code": "1 / 0",
    }).json()
    assert error["status"] == "error" and "ZeroDivisionError" in error["error"]
    assert client.post("/api/kernel/test/restart", headers=headers).json()["status"] == "restarted"
    after = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "test", "code": "x",
    }).json()
    assert after["status"] == "error" and "NameError" in after["error"]


def test_kernel_timeout():
    headers = auth()
    result = client.post("/api/kernel/execute", headers=headers, json={
        "session_id": "slow", "code": "import time\ntime.sleep(5)", "timeout": 1,
    }).json()
    assert result["status"] == "error"
    assert "Timeout" in (result["error"] or "") or "KeyboardInterrupt" in (result["error"] or "")


def test_ipynb_import_and_file_upload():
    headers = auth()
    notebook = {
        "cells": [{"cell_type": "code", "id": "c1", "metadata": {}, "source": ["print(2)"], "outputs": [], "execution_count": None}],
        "metadata": {"kernelspec": {"name": "python3"}}, "nbformat": 4, "nbformat_minor": 5,
    }
    imported = client.post("/api/ipynb/import", headers=headers, files={
        "file": ("demo.ipynb", io.BytesIO(json.dumps(notebook).encode()), "application/json"),
    })
    assert imported.status_code == 200
    assert imported.json()["cells"][0]["source"] == "print(2)"
    uploaded = client.post("/api/files/upload", headers=headers, files={
        "file": ("data.csv", io.BytesIO(b"name,marks\nVinay,95\n"), "text/csv"),
    })
    assert uploaded.status_code == 200
    preview = client.get("/api/files/data.csv/preview", headers=headers).json()
    assert preview["rows"][1] == ["Vinay", "95"]
    rejected = client.post("/api/files/upload", headers=headers, files={
        "file": ("evil.exe", io.BytesIO(b"x"), "application/octet-stream"),
    })
    assert rejected.status_code == 422


def test_ai_fallback_dataset_ml_terminal_comments():
    headers = auth()
    ai = client.post("/api/ai/assist", headers=headers, json={
        "action": "generate", "prompt": "fibonacci code", "code": "",
    }).json()
    assert ai["provider"] == "local-fallback" and "fibonacci" in ai["suggestion"]
    csv_text = "hours,marks\n1,50\n2,60\n3,70\n4,80\n5,90\n6,100"
    analysis = client.post("/api/dataset/analyze", headers=headers, json={"command": csv_text}).json()
    assert analysis["rows"] == 6 and analysis["stats"]["marks"]["mean"] == 75
    ml = client.post("/api/ml/train", headers=headers, json={
        "csv": csv_text, "feature": "hours", "target": "marks",
    }).json()
    assert ml["r2"] > 0.99 and ml["mae"] < 0.01
    terminal = client.post("/api/terminal", headers=headers, json={"command": "echo neuron"}).json()
    assert "neuron" in terminal["output"]
    assert client.post("/api/terminal", headers=headers, json={"command": "rm -rf /"}).status_code == 403
    notebooks = client.get("/api/notebooks", headers=headers).json()
    comment = client.post(f"/api/notebooks/{notebooks[0]['id']}/comments", headers=headers, json={
        "cell_id": "", "text": "Great work Vinay",
    }).json()
    assert comment["author"] == "Vinay"
