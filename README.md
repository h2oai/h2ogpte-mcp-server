# H2OGPTe MCP Server

H2OGPTe MCP Server is a Model Context Protocol (MCP) server that prifor the [H2OGPTe](https://h2o.ai/platform/enterprise-h2ogpte/) project. 
The server is just a local proxy forwarding traffic to [REST API endpoints of H2OGPTe](https://h2ogpte.genai.h2o.ai/swagger-ui/) executed as commnad.

##  Installation

### From Pypi

```sh
pip install h2ogpte-mcp-server
```

### From Github

```sh
# Clone git repository
git clone https://github.com/h2oai/h2ogpte-mcp-server.git

# Use the latest release version
git checkout $(git describe --tags)

make setup
make build

# The command will install h2ogpte-mcp-server to the current python environment
make install
```

## Usage

### Environment Variables
- **H2OGPTE_API_KEY** - (required) H2OGPTe access key. See [documentation](https://docs.h2o.ai/enterprise-h2ogpte/guide/apis#create-an-api-key) on how to get the key.
- **H2OGPTE_SERVER_URL** - The url of H2OGPTe server. Default value is [https://h2ogpte.genai.h2o.ai](https://h2ogpte.genai.h2o.ai).
- **H2OGPTE_ALL_ENDPOINTS_AS_TOOLS** - A boolean flag, specifing whether all REST API endpoints should be represented as MCP tools. If disabled, GET endpoints will be represented as resources. Default value is `true`.
- **H2OGPTE_ENDPOINT_SET** - A set of REST API endpoints that will be used for MCP tools or resources. The default value is `all_without_async_ingest`. Possible values:
  - `all` - All REST API endpoints on the H2OGPTe server
  - `all_without_async_ingest` - All endpoints without asynchronous ingestion endpoints. These endpoints start  and returns a job. E.g.: `create_ingest_upload_job` 
  - `basic` - A mininal set of endpoints for chatting with collections and ingesting new documents.
  - `custom` - A set of endpoints defined by the user. If chossen, the `H2OGPTE_CUSTOM_ENDPOINT_SET_FILE` variable must be set.
- **H2OGPTE_CUSTOM_ENDPOINT_SET_FILE** - A path to file with the list of REST API endpoints. Each endpoint name must be an a separate line. The name of the endpoint is the `operationId` attribute in REST API spec file (e.g.: [https://h2ogpte.genai.h2o.ai/api-spec.yaml](https://h2ogpte.genai.h2o.ai/api-spec.yaml)) 
- **H2OGPTE_CUSTOM_OPENAPI_SPEC_FILE** - A path to OpenAPI spec file in YAML format describing REST API of the H2OGPTe server. If not specified, the file is obtained from the H2OGPTe server itself. This environement variable should be used only for debugging purposes.
- **H2OGPTE_CA_BUNDLE** - A path to an extra PEM CA bundle file to trust on top of the default roots when connecting to the H2OGPTe server. Needed when the server is behind a private certificate authority. `SSL_CERT_FILE`, `SSL_CERT_DIR` and `REQUESTS_CA_BUNDLE` are honored as well, with the trust semantics described in [Connecting to a server behind a private CA](#connecting-to-a-server-behind-a-private-ca).

- **H2OGPTE_TRANSPORT** - The transport used to talk to MCP clients. Possible values are `stdio` (default), `streamable-http` and `sse`. See [Running over HTTP](#running-over-http).
- **H2OGPTE_HTTP_HOST** - The address to listen on with the `streamable-http` and `sse` transports. Default value is `127.0.0.1`.
- **H2OGPTE_HTTP_PORT** - The port to listen on with the `streamable-http` and `sse` transports. Default value is `8000`.

### Running over HTTP

By default, the MCP client starts the server as a subprocess and talks to it over stdio. To run it as a standalone HTTP server instead, set `H2OGPTE_TRANSPORT`:

```sh
H2OGPTE_API_KEY=sk-... H2OGPTE_TRANSPORT=streamable-http h2ogpte-mcp-server
```

The endpoint is `http://127.0.0.1:8000/mcp` for `streamable-http` and `http://127.0.0.1:8000/sse` for `sse`. Prefer `streamable-http`: SSE is deprecated in the MCP specification and is meant for clients that do not support streamable HTTP yet.

- **The server does not authenticate MCP clients.** Every client that can reach the endpoint acts with the configured `H2OGPTE_API_KEY`. Before setting `H2OGPTE_HTTP_HOST` to anything other than a loopback address, put the server behind a proxy that authenticates clients and terminates TLS.
- The `upload_file` and `update_collection_thumbnail` tools are not available over HTTP. They open a path on the machine running the server, so a remote client could use them to read the server's files.

### Connecting to a server behind a private CA

An H2OGPTe deployment on an internal certificate authority serves a certificate that the public roots do not chain to, so the server fails at startup:

```
httpx.ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate
```

Point `H2OGPTE_CA_BUNDLE` (or `SSL_CERT_FILE`) at the CA bundle:

```json
"env": {
  "H2OGPTE_API_KEY": "sk-...",
  "H2OGPTE_SERVER_URL": "https://h2ogpte.internal.example.com",
  "H2OGPTE_CA_BUNDLE": "/etc/ssl/certs/root-ca-bundle.crt"
}
```

`H2OGPTE_CA_BUNDLE` is **added** to the default (certifi) roots rather than replacing them, so a bundle holding only the internal CA still leaves public certificates verifiable. `REQUESTS_CA_BUNDLE` is added the same way, since httpx itself never reads it, but only when `SSL_CERT_FILE` and `SSL_CERT_DIR` are unset: it never widens a store they narrowed. If either path does not exist, or is not a readable PEM bundle, the server says so on stderr; for `H2OGPTE_CA_BUNDLE` it then refuses to start, because starting with the setting ignored only moves the failure to every later request, where it shows up as an opaque `CERTIFICATE_VERIFY_FAILED`.

`SSL_CERT_FILE` and `SSL_CERT_DIR` keep the meaning httpx gives them: they **replace** the trust store, so only the CAs they name are trusted and the public roots are dropped. That is what an operator who pins these variables to an internal CA is asking for, and `H2OGPTE_CA_BUNDLE` is then added on top of that store. `SSL_CERT_FILE` wins when both are set. Because these two are commonly inherited from a shared image rather than set for this server, a stale value in either one is reported on stderr and skipped, leaving the default roots in place, instead of stopping the server from starting.

### Example Configuration
An example MCP server configuration for MCP clients. E.g.: Cursor, Claude Desktop

```json
{
  "mcpServers": {
    "h2ogpte-mcp-server": {
      "command": "h2ogpte-mcp-server",
      "env": {
        "H2OGPTE_API_KEY": "sk-...",
        "H2OGPTE_SERVER_URL": "https://h2ogpte.genai.h2o.ai",
        "H2OGPTE_ALL_ENDPOINTS_AS_TOOLS": "true"
      }
    }
  }
}
```

