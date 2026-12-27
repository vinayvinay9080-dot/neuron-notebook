"""Persistent Python kernel worker. One process = one isolated session.

Protocol: newline-delimited JSON on stdin/stdout.
Request:  {"id": str, "code": str}
Response: {"id": str, "status": "ok"|"error", "stdout": str, "stderr": str,
           "result": str|None, "outputs": [rich outputs], "error": str|None}
Special requests: {"type": "variables"} / {"type": "ping"}
"""
import ast
import base64
import contextlib
import io
import json
import sys
import traceback

DISPLAY_OUTPUTS = []


def _rich(kind, data):
    DISPLAY_OUTPUTS.append({"kind": kind, "data": data})


def display(obj=None, **kwargs):
    """Rich display helper available inside notebooks."""
    if kwargs:
        for kind, data in kwargs.items():
            _rich(kind, data)
        return
    if isinstance(obj, dict) and "kind" in obj and "data" in obj:
        _rich(obj["kind"], obj["data"])
    elif isinstance(obj, (dict, list)):
        _rich("json", obj)
    elif isinstance(obj, str) and obj.strip().startswith("<svg"):
        _rich("svg", obj)
    elif isinstance(obj, str) and obj.strip().startswith("<"):
        _rich("html", obj)
    else:
        # pandas DataFrame / objects with _repr_html_
        html = getattr(obj, "_repr_html_", None)
        if callable(html):
            try:
                _rich("html", html())
                return
            except Exception:
                pass
        _rich("text", repr(obj))


def display_html(html):
    _rich("html", str(html))


def display_json(data):
    _rich("json", data)


def display_svg(svg):
    _rich("svg", str(svg))


def display_table(rows):
    _rich("table", rows)


GLOBALS = {
    "__name__": "__main__",
    "display": display,
    "display_html": display_html,
    "display_json": display_json,
    "display_svg": display_svg,
    "display_table": display_table,
}


def capture_matplotlib():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        for num in plt.get_fignums():
            fig = plt.figure(num)
            buf = io.BytesIO()
            fig.savefig(buf, format="png", bbox_inches="tight")
            encoded = base64.b64encode(buf.getvalue()).decode()
            _rich("image", f"data:image/png;base64,{encoded}")
        plt.close("all")
    except Exception:
        pass


def execute(code):
    DISPLAY_OUTPUTS.clear()
    stdout, stderr = io.StringIO(), io.StringIO()
    result = None
    error = None
    status = "ok"
    try:
        tree = ast.parse(code, mode="exec")
        last_expr = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last_expr = tree.body.pop()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            if tree.body:
                exec(compile(tree, "<cell>", "exec"), GLOBALS)
            if last_expr is not None:
                value = eval(
                    compile(ast.Expression(last_expr.value), "<cell>", "eval"), GLOBALS
                )
                if value is not None:
                    html = getattr(value, "_repr_html_", None)
                    if callable(html):
                        try:
                            _rich("html", html())
                        except Exception:
                            result = repr(value)
                    else:
                        result = repr(value)
            capture_matplotlib()
    except KeyboardInterrupt:
        status = "error"
        error = "KeyboardInterrupt: execution interrupted"
    except BaseException:
        status = "error"
        error = traceback.format_exc()
    return {
        "status": status,
        "stdout": stdout.getvalue(),
        "stderr": stderr.getvalue(),
        "result": result,
        "outputs": list(DISPLAY_OUTPUTS),
        "error": error,
    }


def variables():
    items = []
    for name, value in sorted(GLOBALS.items()):
        if name.startswith("_") or name in {
            "display",
            "display_html",
            "display_json",
            "display_svg",
            "display_table",
        }:
            continue
        if callable(value) and getattr(value, "__module__", None) == "__main__":
            kind = "function"
        elif type(value).__name__ == "module":
            continue
        else:
            kind = type(value).__name__
        shape = getattr(value, "shape", None)
        try:
            preview = repr(value)
        except Exception:
            preview = "<unrepresentable>"
        items.append(
            {
                "name": name,
                "type": kind,
                "value": preview[:300],
                "shape": list(shape) if shape is not None else None,
            }
        )
    return items


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        req_id = request.get("id")
        if request.get("type") == "ping":
            response = {"id": req_id, "status": "ok", "pong": True}
        elif request.get("type") == "variables":
            response = {"id": req_id, "status": "ok", "variables": variables()}
        else:
            response = {"id": req_id, **execute(request.get("code", ""))}
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
