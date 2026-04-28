from typing import Dict, Any, Optional, Callable
import asyncio
import logging

logger = logging.getLogger(__name__)


class OAuthManager:
    def __init__(self):
        self.pending_auth: Dict[str, Dict[str, Any]] = {}

    def initiate_flow(
        self,
        provider: str,
        redirect_uri: str,
        state: Optional[str] = None,
    ) -> Dict[str, Any]:
        from ..connectors.microsoft import MicrosoftConnector
        from ..connectors.google import GoogleConnector
        from ..connectors.slack import SlackConnector

        connectors = {
            "microsoft": MicrosoftConnector,
            "google": GoogleConnector,
            "slack": SlackConnector,
        }

        connector_class = connectors.get(provider.lower())
        if not connector_class:
            raise ValueError(f"Unknown provider: {provider}")

        connector = connector_class(
            client_id=self._get_client_id(provider),
            client_secret=self._get_client_secret(provider),
            tenant_id=getattr(self, "_get_tenant_id", lambda: None)() if provider == "microsoft" else None,
        )

        auth_result = asyncio.get_event_loop().run_until_complete(
            connector.authenticate(redirect_uri=redirect_uri)
        )

        self.pending_auth[state] = {
            "connector": connector,
            "provider": provider,
            "redirect_uri": redirect_uri,
        }

        return auth_result

    async def handle_callback(
        self,
        provider: str,
        code: str,
        state: str,
    ) -> Dict[str, Any]:
        from ..connectors.microsoft import MicrosoftConnector
        from ..connectors.google import GoogleConnector
        from ..connectors.slack import SlackConnector

        connectors = {
            "microsoft": MicrosoftConnector,
            "google": GoogleConnector,
            "slack": SlackConnector,
        }

        connector_class = connectors.get(provider.lower())
        if not connector_class:
            raise ValueError(f"Unknown provider: {provider}")

        connector = connector_class(
            client_id=self._get_client_id(provider),
            client_secret=self._get_client_secret(provider),
            tenant_id=self._get_tenant_id() if provider == "microsoft" else None,
        )

        token_data = await connector.authenticate(code=code, redirect_uri=self.pending_auth.get(state, {}).get("redirect_uri"))

        del self.pending_auth[state]
        return token_data

    def _get_client_id(self, provider: str) -> str:
        import os
        return os.getenv(f"{provider.upper()}_CLIENT_ID", "")

    def _get_client_secret(self, provider: str) -> str:
        import os
        return os.getenv(f"{provider.upper()}_CLIENT_SECRET", "")

    def _get_tenant_id(self) -> str:
        import os
        return os.getenv("MICROSOFT_TENANT_ID", "")