from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
from typing import Optional
from enum import Enum

class EndpointSet(Enum):
    BASIC = "basic"
    ALL = "all"
    ALL_WITHOUT_ASYNC_INGEST = "all_without_async_ingest"
    CUSTOM = "custom"

class Transport(Enum):
    STDIO = "stdio"
    STREAMABLE_HTTP = "streamable-http"
    SSE = "sse"

class Settings(BaseSettings):
    server_url: str = Field("https://h2ogpte.genai.h2o.ai")
    api_key: str = Field()
    all_endpoints_as_tools: bool = Field(True)
    endpoint_set: EndpointSet = Field(EndpointSet.ALL_WITHOUT_ASYNC_INGEST, case_sensitive=False)
    custom_endpoint_set_file: Optional[str] = Field(None)
    custom_openapi_spec_file: Optional[str] = Field(None)
    # Path to an extra PEM CA bundle file to trust on top of certifi, for a
    # server_url behind a private CA. SSL_CERT_FILE, SSL_CERT_DIR and
    # REQUESTS_CA_BUNDLE are honored too; see ssl_utils.
    ca_bundle: Optional[str] = Field(None)
    transport: Transport = Field(Transport.STDIO)
    # Used only by the HTTP transports. Every client that can reach the endpoint
    # acts with api_key, so listen on loopback unless told otherwise.
    http_host: str = Field("127.0.0.1")
    http_port: int = Field(8000, ge=1, le=65535)

    @field_validator("server_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        # A trailing slash yields "<url>//api/v1", which the ingress answers with
        # a 301 redirect the client does not follow — strip it so any mistakenly
        # configured trailing slash still works.
        return v.rstrip("/")

settings = Settings(_env_prefix="H2OGPTE_")
basic_endpoints = [
    "create_collection",
    "list_collections",
    "update_collection",
    "update_collection_prompt_template",
    "delete_collection_prompt_template",
    "reset_collection_prompt_settings",
    "get_collection_settings",
    "update_collection_settings",
    "get_collection_chat_settings",
    "update_collection_chat_settings",
    "list_documents_for_collection",
    "insert_document_into_collection",
    "delete_document_from_collection",
    "list_chat_sessions_for_collection",
    "list_documents",
    "update_document",
    "create_prompt_template",
    "list_prompt_templates",
    "get_default_prompt_template",
    "update_prompt_template",
    "upload_file",
    "ingest_upload",
    "ingest_from_plain_text",
    "ingest_from_website",
    "ingest_from_s3",
    "ingest_from_gcs",
    "ingest_from_azure_blob_storage",
    "create_chat_session",
    "list_chat_sessions",
    "update_chat_session",
    "update_chat_session_prompt_template",
    "delete_chat_session_prompt_template",
    "get_completion",
    "list_models",
    "list_embedding_models",
    "get_default_embedding_model",
]
