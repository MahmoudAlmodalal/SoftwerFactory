import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import studio_elements as elements


class Elements(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "project"
        self.root.mkdir()

    def execute(self, **kwargs):
        return elements.execute(self.root, self.home, kwargs, {"inputs": {"first": 3}})

    def test_code_reads_explicit_inputs_in_isolated_process(self):
        result = self.execute(
            kind="code",
            language="python",
            code="output = {'total': inputs['first'] + data['value']}",
            input={"value": 5},
        )
        self.assertEqual(result["output"], {"total": 8})
        self.assertEqual(result["status"], "success")

    def test_only_operator_registered_connectors_at_reviewed_revision(self):
        registry = self.home / ".config/agentc/connectors.json"
        registry.parent.mkdir(parents=True)
        item = {"kind": "cli", "argv": ["/usr/bin/true"]}
        registry.write_text(json.dumps({"lint": item}))
        registry.chmod(0o600)
        node = {"kind": "cli", "connector": "lint"}
        node["pin"] = elements.connector(self.root, self.home, node)[0]
        self.assertEqual(self.execute(**node)["status"], "success")
        registry.write_text(json.dumps({"lint": dict(item, argv=["/usr/bin/false"])}))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.execute(**node)
        with self.assertRaises(ValueError):
            self.execute(kind="cli", connector="unknown", argv=["/usr/bin/true"])

    def test_local_mcp_tool_and_api_unknown_receipt(self):
        from unittest.mock import patch

        server = self.home / "mcp.py"
        server.write_text("""import sys,json
for line in sys.stdin:
    msg=json.loads(line)
    if 'id' not in msg: continue
    data={'initialize':{'protocolVersion':'2025-06-18'},'tools/list':{'tools':[{'name':'inspect'}]},'tools/call':{'text':msg['params'].get('arguments',{}).get('input')}}[msg['method']]
    print(json.dumps({'id':msg['id'],'result':data}),flush=True)
""")
        registry = self.home / ".config/agentc/connectors.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(
            json.dumps(
                {
                    "test": {
                        "kind": "mcp",
                        "tool": "inspect",
                        "argv": ["/usr/bin/python3", str(server)],
                    },
                    "echo": {
                        "kind": "api",
                        "url": "https://example.invalid/echo",
                        "method": "POST",
                    },
                }
            )
        )
        registry.chmod(0o600)
        node = {"kind": "mcp", "connector": "test", "input": {"input": "demo"}}
        node["pin"] = elements.connector(self.root, self.home, node)[0]
        self.assertEqual(self.execute(**node)["output"], {"text": "demo"})
        node.update(kind="api", connector="echo")
        node["pin"] = elements.connector(self.root, self.home, node)[0]
        with patch("http.client.HTTPSConnection.request", side_effect=TimeoutError):
            self.assertEqual(self.execute(**node)["status"], "unknown")

    @unittest.skipUnless(
        importlib.util.find_spec("_quickjs"), "Optional QuickJS runtime"
    )
    def test_javascript_isolated_json(self):
        result = self.execute(
            kind="code",
            language="javascript",
            code="return {total:inputs.first+data.value}",
            input={"value": 4},
        )
        self.assertEqual(result["output"], {"total": 7})

    def test_transform_cannot_read_project_or_return_symlinks(self):
        path = self.root / "private"
        path.write_text("secret")
        self.assertEqual(
            self.execute(
                kind="code",
                language="python",
                code=f"output=open({str(path)!r}).read()",
            )["status"],
            "failure",
        )
        self.assertEqual(
            self.execute(
                kind="code",
                language="python",
                code=f"import os;os.symlink({str(path)!r},'result.json');os._exit(0)",
            )["status"],
            "failure",
        )
