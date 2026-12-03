import json
import os
import queue
import subprocess
import sys
import threading

import yaml

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


def _spec(tmp_path, unused_operations):
    # Enough operations outside the basic set that the "Skipping tool" lines
    # exceed the 8 KiB text buffer, as the real h2oGPTe spec does.
    paths = {
        "/models": {"get": {"operationId": "list_models", "responses": {"200": {"description": "ok"}}}}
    }
    for i in range(unused_operations):
        paths[f"/unused_operation_number_{i}"] = {
            "post": {"operationId": f"unused_operation_number_{i}", "responses": {"200": {"description": "ok"}}}
        }
    spec = {"openapi": "3.0.0", "info": {"title": "t", "version": "1"}, "paths": paths}
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(spec))
    return str(path)


def test_stdout_carries_only_protocol_messages(tmp_path):
    # Drop inherited server and trust settings so only the ones below apply.
    inherited = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("H2OGPTE_", "SSL_CERT_")) and k != "REQUESTS_CA_BUNDLE"
    }
    env = {
        **inherited,
        "PYTHONPATH": SRC,
        "H2OGPTE_API_KEY": "test",
        "H2OGPTE_SERVER_URL": "https://127.0.0.1:9",
        "H2OGPTE_ENDPOINT_SET": "basic",
        "H2OGPTE_CUSTOM_OPENAPI_SPEC_FILE": _spec(tmp_path, unused_operations=400),
    }
    proc = subprocess.Popen(
        [sys.executable, "-c", "from h2ogpte_mcp_server import main; main()"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        text=True,
    )
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(l) for l in proc.stdout], daemon=True).start()
    try:
        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
        }
        proc.stdin.write(json.dumps(initialize) + "\n")
        proc.stdin.flush()
        line = lines.get(timeout=60)
    finally:
        proc.kill()
        proc.wait()

    # A stdio MCP client parses every stdout line as JSON-RPC. Startup chatter
    # written there corrupts the initialize response, and the client hangs
    # until it times out, so the agent reports the server's tools as missing.
    message = json.loads(line)
    assert message["id"] == 1
    assert "result" in message
