import sys
import httpx
import yaml
from fastmcp import FastMCP
from fastmcp.server.openapi import FastMCPOpenAPI
from fastmcp.utilities.openapi import OpenAPIParser
from fastmcp.server.openapi import MCPType, RouteMap
from fastmcp.resources.resource_manager import ResourceManager
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .settings import settings, basic_endpoints
from .tools import register_custom_tools
from .settings import EndpointSet, Transport
from .spec_utils import relax_nullable_enums
from .ssl_utils import build_ssl_context
from typing import List

LOOPBACK_HOSTS = ["127.0.0.1", "localhost"]

# These tools take a path and open it on the machine running this server.
LOCAL_FILE_TOOLS = ["upload_file", "update_collection_thumbnail"]

async def start_server():
    # Diagnostics go to stderr: stdout is the MCP stdio channel (h2oai/h2ogpte#12739).
    print(f"Starting H2OGPTe MCP API server with endpoint set '{settings.endpoint_set.value}'.", file=sys.stderr)
    mux_service_url = settings.server_url

    # Built once and shared by both clients: it adds H2OGPTE_CA_BUNDLE to the
    # trust store so a deployment behind a private CA verifies, instead of
    # failing with CERTIFICATE_VERIFY_FAILED before a single tool is
    # registered. SSL_CERT_FILE and SSL_CERT_DIR keep the meaning httpx gives
    # them, replacing the store rather than extending it; see ssl_utils.
    ssl_context = build_ssl_context(settings.ca_bundle)

    # Load your OpenAPI spec
    openapi_spec = await load_openapi_spec(mux_service_url, ssl_context)

    # Create an HTTP client for your API
    headers = {"Authorization": f"Bearer {settings.api_key}"}
    client = httpx.AsyncClient(
        base_url=f"{mux_service_url}/api/v1",
        headers=headers,
        follow_redirects=True,
        verify=ssl_context,
    )

    # Default route maps for FastMCP 2.6.1
    route_maps = [
        RouteMap(methods=["GET"], pattern=r".*\{.*\}.*", mcp_type=MCPType.RESOURCE_TEMPLATE),
        RouteMap(methods=["GET"], pattern=r".*", mcp_type=MCPType.RESOURCE),
        RouteMap(methods="*", pattern=r".*", mcp_type=MCPType.TOOL),
    ]

    if settings.all_endpoints_as_tools:
        route_maps = [RouteMap(methods="*", pattern=r".*", mcp_type=MCPType.TOOL)]
        
    # Create the MCP server
    # Enforcing the old parser, the experimental parser does not work as expected.
    mcp = FastMCPOpenAPI(
        openapi_spec=openapi_spec, 
        client=client,
        name="H2OGPTe MCP API server",
        route_maps=route_maps,
    )

    await register_custom_tools(mcp)

    if settings.endpoint_set == EndpointSet.ALL_WITHOUT_ASYNC_INGEST:
        await remove_create_job_tools(mcp)
    elif settings.endpoint_set == EndpointSet.BASIC:
        await reduce_tools_and_resources(mcp, basic_endpoints)
    elif settings.endpoint_set == EndpointSet.CUSTOM:
        if not settings.custom_endpoint_set_file:
            raise ValueError("Custom endpoint set file is not set. Please set the CUSTOM_ENDPOINT_SET_FILE environment variable.")
        with open(settings.custom_endpoint_set_file, "r") as f:
            custom_endpoints = [endpoint.strip() for endpoint in f.readlines()]
            print(f"Custom endpoints: {custom_endpoints}", file=sys.stderr)
            await reduce_tools_and_resources(mcp, custom_endpoints)
    elif settings.endpoint_set == EndpointSet.ALL:
        pass

    if settings.transport == Transport.STDIO:
        await mcp.run_async()
    else:
        await remove_local_file_tools(mcp)
        await run_http(mcp)


async def run_http(mcp: FastMCP):
    middleware = []
    if settings.http_host in LOOPBACK_HOSTS:
        # Without a Host check, a web page could reach the loopback endpoint
        # from the user's browser through DNS rebinding.
        middleware.append(Middleware(TrustedHostMiddleware, allowed_hosts=LOOPBACK_HOSTS))
    else:
        print(
            f"WARNING: listening on {settings.http_host} without authentication. Every client that can "
            "reach this endpoint can use the configured H2OGPTe API key.",
            file=sys.stderr,
        )
    await mcp.run_async(
        transport=settings.transport.value,
        host=settings.http_host,
        port=settings.http_port,
        middleware=middleware,
    )


async def remove_local_file_tools(mcp: FastMCP):
    # Over stdio the client and the server share a machine. Over HTTP they may
    # not, and a client could read any file this process has access to.
    tools = await mcp.get_tools()
    for tool in LOCAL_FILE_TOOLS:
        if tool in tools:
            print(f"Skipping tool {tool}: not available over HTTP", file=sys.stderr)
            mcp.remove_tool(tool)


async def load_openapi_spec(mux_service_url, ssl_context):
    if settings.custom_openapi_spec_file:
        with open(settings.custom_openapi_spec_file, "r") as f:
            openapi_spec = yaml.load(f, Loader=yaml.CLoader)
    else:
        client = httpx.AsyncClient(
            base_url=f"{mux_service_url}",
            follow_redirects=True,
            verify=ssl_context,
        )
        response = await client.get("/api-spec.yaml")
        yaml_spec = response.content
        openapi_spec = yaml.load(yaml_spec, Loader=yaml.CLoader)
    # Normalize OpenAPI 3.0 nullable-enum fields (e.g. Collection.vex_encryption)
    # so strict output-schema validation accepts the null the API can return.
    relax_nullable_enums(openapi_spec)
    return openapi_spec


async def remove_create_job_tools(mcp: FastMCP):
    tools = await mcp.get_tools()
    for tool in tools.keys():
        if tool.startswith("create_") and tool.endswith("_job"):
            print(f"Skipping tool {tool}", file=sys.stderr)
            mcp.remove_tool(tool)


async def reduce_tools_and_resources(mcp: FastMCP, endpoints: List[str]):
    tools = await mcp.get_tools()
    for tool in tools.keys():
        if tool not in endpoints:
            print(f"Skipping tool {tool}", file=sys.stderr)
            mcp.remove_tool(tool)

    resources = await mcp.get_resources()
    resource_templates = await mcp.get_resource_templates()
    mcp._resource_manager = ResourceManager()

    for resource_name, resource in resources.items():
        if resource_name in endpoints:
            mcp.add_resource(resource)
        else:
            print(f"Skipping resource {resource_name}", file=sys.stderr)

    for resource_template_name, resource_template in resource_templates.items():
        if resource_template_name in endpoints:
            mcp.add_resource_template(resource_template)
        else:
            print(f"Skipping resource template {resource_template_name}", file=sys.stderr)
