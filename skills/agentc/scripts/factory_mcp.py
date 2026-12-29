"""Bundled stdio MCP server. Pure data, no project, network or credential access needed."""
import json
import sys

TOOL = {
    "name": "form_schema",
    "description": "Compile a local form definition into a typed model with test inputs.",
    "inputSchema": {
        "type": "object",
        "properties": {"fields": {"type": "array", "items": {"type": "array"}}},
        "required": ["fields"],
        "additionalProperties": False,
    },
}


def compile_fields(fields):
    samples = {"text": "مثال", "tel": "0501234567", "number": "12.50",
               "datetime-local": "2030-01-01T09:00"}
    return [{"label": label, "type": kind, "example": samples[kind]}
            for label, kind in fields]


def handle(method, params):
    if method == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "agentc-forms", "version": "1.0.0"}}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call" and params["name"] == TOOL["name"]:
        data = compile_fields(params["arguments"]["fields"])
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
    raise ValueError("Unknown method")


if __name__ == "__main__":
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        try:
            reply["result"] = handle(message["method"], message.get("params", {}))
        except (KeyError, TypeError, ValueError):
            reply["error"] = {"code": -32602, "message": "Invalid method or input"}
        print(json.dumps(reply), flush=True)
