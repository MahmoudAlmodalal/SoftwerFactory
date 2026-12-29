"""Explicit, bounded local planning. Nothing returned by a model is executable."""
from http.client import HTTPConnection, HTTPException
import json
import re

from customize import check
from factory_planner import validate_plan

INSTRUCTION = """Plan a web project. Return only JSON with a features array of objects:
{"id":"short-ascii-slug","title":"user-facing requirement","depends":["other-id"],
"acceptance":"specific verifiable result","allowed_paths":["src/module.js","tests/module.test.js"]}.
Use the user's language. Include happy and failure paths, assign separate files per feature.
Use only real dependencies, no cycles. Omit integration (added by the coordinator).
Never include commands, credentials, tool names or permissions."""


def _request(model, goal, instruction):
    check(isinstance(model, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,95}", model),
          "Invalid model name")
    check(not re.search(r"[:/-]cloud(?:$|[-:])", model, re.I), "Choose a locally installed model")
    # No project files, inherited proxy settings, redirects or secrets.
    client = HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        request = {"model": model, "system": instruction, "prompt": goal,
                   "format": "json", "stream": False,
                   "options": {"temperature": 0, "num_predict": 4096}}
        client.request("POST", "/api/generate", json.dumps(request).encode(),
                       {"Content-Type": "application/json"})
        response = client.getresponse()
        check(response.status == 200, "Check the installed Ollama model")
        raw = response.read(524289)
        check(len(raw) <= 524288, "Model response too large")
        result = json.loads(raw)
        check(isinstance(result, dict) and result.get("done") is True
              and result.get("done_reason") != "length" and isinstance(result.get("response"), str),
              "Incomplete model response")
        return result["response"]
    except (HTTPException, OSError, RecursionError) as exc:
        raise ValueError("Local Ollama planner unavailable or response invalid") from exc
    finally:
        client.close()

def generate(model, goal):
    return validate_plan(_request(model, goal, INSTRUCTION))


def generate_forms(model, goal):
    import factory_forms
    return factory_forms.recipes(_request(model, goal, factory_forms.INSTRUCTION))


def generate_domain(model, goal):
    """Retry malformed proposals once, without granting code execution or adding context."""
    import factory_domain
    instruction = factory_domain.INSTRUCTION
    for attempt in range(2):
        proposed = _request(model, goal, instruction)
        try:
            return factory_domain.design(goal, proposed)
        except ValueError as exc:
            if attempt:
                raise
            # Supply only validator feedback. Keep rejected content out of the next request.
            message = "Malformed JSON" if isinstance(exc, json.JSONDecodeError) else str(exc)[:120]
            instruction += "\nCorrect the following validation problem in the new design: " + message
