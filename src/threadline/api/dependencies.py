"""Resolve the services the routers need from the running application."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from threadline.plugins.registry import PluginRegistryStore
from threadline.services.graph_service import GraphService
from threadline.services.investigation_service import InvestigationService
from threadline.services.transform_service import TransformService
from threadline.storage.secret_store import SecretStore


def get_registry_store(request: Request) -> PluginRegistryStore:
    """Return the plugin registry store."""
    return cast(PluginRegistryStore, request.app.state.registry)


def get_secret_store(request: Request) -> SecretStore:
    """Return the secret store."""
    return cast(SecretStore, request.app.state.secret_store)


def get_investigation_service(request: Request) -> InvestigationService:
    """Return the investigation service."""
    return cast(InvestigationService, request.app.state.investigation_service)


def get_graph_service(request: Request) -> GraphService:
    """Return the graph service."""
    return cast(GraphService, request.app.state.graph_service)


def get_transform_service(request: Request) -> TransformService:
    """Return the transform service."""
    return cast(TransformService, request.app.state.transform_service)


RegistryStore = Annotated[PluginRegistryStore, Depends(get_registry_store)]
Secrets = Annotated[SecretStore, Depends(get_secret_store)]
Investigations = Annotated[InvestigationService, Depends(get_investigation_service)]
Graph = Annotated[GraphService, Depends(get_graph_service)]
Transforms = Annotated[TransformService, Depends(get_transform_service)]
