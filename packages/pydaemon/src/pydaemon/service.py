"""IDaemonService ABC and ServiceRegistry for namespace-based dispatch."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class IDaemonService(ABC):
    """Any tool registers one or more of these with the daemon."""

    @property
    @abstractmethod
    def namespace(self) -> str:
        """JSON-RPC method prefix, e.g. 'polaris', 'lint', 'docs'."""
        ...

    @abstractmethod
    async def handle(self, method: str, params: dict[str, Any]) -> Any:
        """Dispatch a request within this namespace.
        method is the part after the namespace prefix.
        e.g. for 'polaris.get_definition', method='get_definition'."""
        ...

    async def start(self) -> None:
        """Called once when the daemon starts. Init DB, file watchers, etc."""

    async def stop(self) -> None:
        """Called on daemon shutdown. Cleanup resources."""


class ServiceRegistry:
    """Thread-safe registry. Services register at daemon startup."""

    def __init__(self) -> None:
        self._services: dict[str, IDaemonService] = {}

    def register(self, service: IDaemonService) -> None:
        ns = service.namespace
        if ns in self._services:
            raise ValueError(f"Namespace '{ns}' already registered")
        self._services[ns] = service

    def unregister(self, namespace: str) -> None:
        self._services.pop(namespace, None)

    def resolve(self, full_method: str) -> tuple[IDaemonService, str]:
        """Resolve 'namespace.method' -> (service, method).

        Also handles built-in 'daemon.*' methods by returning (None, method).
        """
        parts = full_method.split(".", 1)
        if len(parts) != 2:
            raise KeyError(f"Invalid method format: '{full_method}' (expected 'namespace.method')")
        namespace, method = parts
        if namespace == "daemon":
            return None, method  # type: ignore[return-value]
        service = self._services.get(namespace)
        if service is None:
            raise KeyError(f"No service registered for namespace '{namespace}'")
        return service, method

    def list_services(self) -> list[dict[str, str]]:
        return [
            {"namespace": ns, "type": type(svc).__name__}
            for ns, svc in self._services.items()
        ]

    @property
    def namespaces(self) -> list[str]:
        return list(self._services.keys())
