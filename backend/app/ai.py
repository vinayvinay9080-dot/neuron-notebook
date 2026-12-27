"""AI assistant: OpenAI-compatible provider or labelled local fallback."""
import json
import os
import re
import urllib.request


def _external(prompt: str) -> str | None:
    key = os.getenv("AI_API_KEY")
    if not key:
        return None
    base = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("AI_MODEL", "gpt-4o-mini")
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are the NEURON NOTEBOOK assistant by Vinay. "
                    "Return concise, correct Python/markdown help.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode()
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"]


def _local(action: str, prompt: str, code: str) -> str:
    text = (prompt + " " + code).lower()
    if action == "generate":
        if "csv" in text or "pandas" in text or "dataframe" in text:
            return (
                "import pandas as pd\n\n"
                "df = pd.read_csv('data.csv')\n"
                "print(df.shape)\n"
                "display(df.head())\n"
                "print(df.describe(include='all'))"
            )
        if "chart" in text or "plot" in text or "graph" in text:
            return (
                "import matplotlib.pyplot as plt\n\n"
                "x = [1, 2, 3, 4, 5]\n"
                "y = [value ** 2 for value in x]\n"
                "plt.plot(x, y, marker='o')\n"
                "plt.title('My chart')\n"
                "plt.xlabel('x')\n"
                "plt.ylabel('y')\n"
                "plt.show()"
            )
        if "fibonacci" in text:
            return (
                "def fibonacci(n):\n"
                "    a, b = 0, 1\n"
                "    for _ in range(n):\n"
                "        yield a\n"
                "        a, b = b, a + b\n\n"
                "print(list(fibonacci(10)))"
            )
        if "sql" in text:
            return "SELECT *\nFROM your_table\nWHERE condition = 'value'\nLIMIT 10;"
        return (
            f"# Starter code for: {prompt.strip() or 'your task'}\n"
            "def solve():\n"
            "    result = []\n"
            "    # TODO: add your logic here\n"
            "    return result\n\n"
            "print(solve())"
        )
    if action == "explain":
        lines = [line for line in code.splitlines() if line.strip()]
        funcs = re.findall(r"def\s+(\w+)", code)
        imports = re.findall(r"^(?:import|from)\s+([\w.]+)", code, re.M)
        parts = [f"This cell has {len(lines)} non-empty line(s)."]
        if imports:
            parts.append("It imports: " + ", ".join(imports) + ".")
        if funcs:
            parts.append("It defines function(s): " + ", ".join(funcs) + ".")
        if "for " in code:
            parts.append("It contains a loop that repeats a block of code.")
        if "print(" in code:
            parts.append("It prints output to the cell output area.")
        return " ".join(parts)
    if action == "debug":
        hints = []
        if "NameError" in prompt or "not defined" in prompt:
            hints.append("A name is used before it is defined — run the cell that creates it first, and check spelling/capitalisation.")
        if "IndentationError" in prompt:
            hints.append("Indentation is inconsistent — use 4 spaces per level and do not mix tabs and spaces.")
        if "SyntaxError" in prompt:
            hints.append("Check for a missing colon, bracket or quote on the line named in the traceback.")
        if "ModuleNotFoundError" in prompt:
            hints.append("The library is not installed in the kernel environment — install it or use an available library.")
        if "TypeError" in prompt:
            hints.append("An operation received the wrong type — print type(value) before the failing line.")
        if not hints:
            hints.append("Read the last line of the traceback first, then check the exact line it names and the values used there.")
        return "\n".join(f"- {hint}" for hint in hints)
    if action == "document":
        funcs = re.findall(r"def\s+(\w+)\(([^)]*)\)", code)
        if funcs:
            name, args = funcs[0]
            return f'def {name}({args}):\n    """TODO: describe what {name} does.\n\n    Args: {args or "none"}\n    Returns: describe the return value.\n    """'
        return "# Documentation\n\nDescribe the goal of this notebook, the data used, and the key results."
    if action == "test":
        funcs = re.findall(r"def\s+(\w+)", code)
        name = funcs[0] if funcs else "solve"
        return (
            f"def test_{name}():\n"
            f"    assert {name}() is not None\n\n"
            f"test_{name}()\nprint('tests passed')"
        )
    return (
        "Local fallback assistant: ask me to generate code, explain a cell, "
        "debug an error, write documentation or generate a test. "
        "Configure AI_API_KEY on the backend for a full LLM."
    )


def assist(action: str, prompt: str = "", code: str = "") -> dict:
    full_prompt = f"Action: {action}\nRequest: {prompt}\nCode:\n{code}"
    try:
        external = _external(full_prompt)
    except Exception as exc:  # provider configured but unreachable
        return {
            "provider": "local-fallback",
            "suggestion": _local(action, prompt, code),
            "note": f"External AI provider failed ({type(exc).__name__}); local fallback used.",
        }
    if external:
        return {"provider": "external-llm", "suggestion": external, "note": None}
    return {
        "provider": "local-fallback",
        "suggestion": _local(action, prompt, code),
        "note": "No AI_API_KEY configured; rule-based local fallback used.",
    }
