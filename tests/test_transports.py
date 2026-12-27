import asyncio
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
import yaml
from fastmcp import Client
from fastmcp.client.transports import SSETransport, StdioTransport, StreamableHttpTransport

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
COMMAND = ["-c", "from h2ogpte_mcp_server import main; main()"]
LOCAL_FILE_TOOLS = {"upload_file", "update_collection_thumbnail"}


@pytest.fixture
def env(tmp_path):
    ok = {"200": {"description": "ok"}}
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "t", "version": "1"},
        "paths": {
            "/models": {"get": {"operationId": "list_models", "responses": ok}},
            "/uploads": {"put": {"operationId": "upload_file", "responses": ok}},
            "/thumbnail": {"put": {"operationId": "update_collection_thumbnail", "responses": ok}},
        },
    }
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump(spec))
    # Drop inherited server and trust settings so only the ones below apply.
    inherited = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("H2OGPTE_", "FASTMCP_", "SSL_CERT_")) and k != "REQUESTS_CA_BUNDLE"
    }
    return {
        **inherited,
        "PYTHONPATH": SRC,
        "H2OGPTE_API_KEY": "test",
        "H2OGPTE_SERVER_URL": "https://127.0.0.1:9",
        "H2OGPTE_CUSTOM_OPENAPI_SPEC_FILE": str(path),
    }


@pytest.fixture
def http_server(env, tmp_path):
    procs = []

    def start(transport, **extra):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log = tmp_path / "server.log"
        with open(log, "w") as stderr:
            proc = subprocess.Popen(
                [sys.executable, *COMMAND],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=stderr,
                env={**env, "H2OGPTE_TRANSPORT": transport, "H2OGPTE_HTTP_PORT": str(port), **extra},
            )
        procs.append(proc)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            assert proc.poll() is None, log.read_text()
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return port, log
            except OSError:
                time.sleep(0.1)
        raise AssertionError(f"server did not start: {log.read_text()}")

    yield start
    for proc in procs:
        proc.kill()
        proc.wait()


async def _tool_names(transport):
    async with Client(transport, timeout=60) as client:
        return {tool.name for tool in await client.list_tools()}


@pytest.mark.parametrize(
    "transport, client_transport, path",
    [("streamable-http", StreamableHttpTransport, "/mcp"), ("sse", SSETransport, "/sse")],
)
def test_http_transports_serve_tools_except_local_file_ones(http_server, transport, client_transport, path):
    port, _ = http_server(transport)
    tools = asyncio.run(_tool_names(client_transport(f"http://127.0.0.1:{port}{path}")))
    assert "list_models" in tools
    assert not tools & LOCAL_FILE_TOOLS


def test_stdio_is_the_default_and_keeps_local_file_tools(env):
    tools = asyncio.run(_tool_names(StdioTransport(sys.executable, COMMAND, env=env)))
    assert {"list_models"} | LOCAL_FILE_TOOLS <= tools


def test_loopback_rejects_foreign_host_header(http_server):
    port, log = http_server("streamable-http")
    url = f"http://127.0.0.1:{port}/mcp"
    assert httpx.post(url, headers={"Host": "attacker.example"}, json={}, trust_env=False).text == "Invalid host header"
    assert httpx.post(url, json={}, trust_env=False).text != "Invalid host header"
    assert "WARNING: listening on" not in log.read_text()


def test_non_loopback_host_warns_about_missing_authentication(http_server):
    _, log = http_server("streamable-http", H2OGPTE_HTTP_HOST="0.0.0.0")
    assert "WARNING: listening on 0.0.0.0 without authentication" in log.read_text()


def test_unknown_transport_is_rejected(env):
    proc = subprocess.run(
        [sys.executable, *COMMAND],
        env={**env, "H2OGPTE_TRANSPORT": "carrier-pigeon"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0
    assert "carrier-pigeon" in proc.stderr
