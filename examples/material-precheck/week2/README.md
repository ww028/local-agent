# Week 2: Local material precheck lab

This example is separate from the Local-Agent application. It uses the existing backend virtual environment and an installed local Ollama model. It does not store drafts, download weights, or make outbound service calls.

## Run

From the repository root, with Ollama listening on `127.0.0.1:11434` and `qwen3:14b` installed:

```sh
backend/.venv/bin/python -m uvicorn app:app --app-dir examples/material-precheck/week2 --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765/`. The default example should show a present name and a missing email. Rule scope is `all`, `student`, or `staff`. `无依据` means that no applicable rule requires the field, including when only an optional rule applies.

The model makes one allow-listed read-only call, whose result is bound to the request on the server. A separate structured generation extracts two booleans from the material. Code derives the draft status and citations: conflicting applicable rules take precedence; no applicable required rule means no basis for a missing-item decision. A malformed extraction never becomes a draft. The interface confirms cancellation immediately; the server cancels its pending task on disconnect, but the lab does not measure when the inference process frees model resources.

## Verify

```sh
backend/.venv/bin/python -m pytest -q -c backend/pyproject.toml examples/material-precheck/week2/test_lab.py
backend/.venv/bin/python examples/material-precheck/week2/test_lab.py --live /tmp/precheck-week2-new.json
```

The live command needs the lab and Ollama to be running. Use a fresh report path. The suite includes the original ten samples and two new cases in which the same rules apply differently to students and staff. The local sample score is a regression result, not a measure of production accuracy.
