"""
Connector factory for dynamic connector instantiation.

Creates connector instances based on connector type with proper
tenant isolation and configuration.
"""

import logging
from typing import Any, Dict, Optional

from connectors.base import BaseConnector, ConnectorRegistry
from connectors.microsoft.onedrive import OneDriveConnector
from connectors.microsoft.outlook import OutlookConnector
from connectors.microsoft.sharepoint import SharePointConnector
from connectors.google.drive import GoogleDriveConnector
from connectors.google.gmail import GmailConnector
from connectors.slack.client import SlackConnector
from connectors.salesforce.client import SalesforceConnector
from connectors.hubspot.client import HubSpotConnector
from connectors.sap.client import SAPConnector

logger = logging.getLogger(__name__)


# Register all connectors
ConnectorRegistry.register("microsoft_onedrive", OneDriveConnector)
ConnectorRegistry.register("microsoft_outlook", OutlookConnector)
ConnectorRegistry.register("microsoft_sharepoint", SharePointConnector)
ConnectorRegistry.register("google_drive", GoogleDriveConnector)
ConnectorRegistry.register("google_gmail", GmailConnector)
ConnectorRegistry.register("slack", SlackConnector)
ConnectorRegistry.register("salesforce", SalesforceConnector)
ConnectorRegistry.register("hubspot", HubSpotConnector)
ConnectorRegistry.register("sap", SAPConnector)


async def get_connector_instance(
    connector_type: str,
    tenant_id: str,
    credentials: Dict[str, str],
    config: Dict[str, Any] = None,
) -> Optional[BaseConnector]:
    """
    Create a connector instance by type.
    
    Args:
        connector_type: Type of connector to create
        tenant_id: Tenant identifier for isolation
        credentials: OAuth tokens or API keys
        config: Optional connector configuration
        
    Returns:
        Connector instance or None if type not supported
    """
    connector = ConnectorRegistry.create(
        connector_type=connector_type,
        tenant_id=tenant_id,
        credentials=credentials,
        config=config,
    )
    
    if connector is None:
        logger.error(f"Failed to create connector: {connector_type}")
    
    return connector


async def get_all_connectors_for_tenant(
    tenant_id: str,
    credentials_by_type: Dict[str, Dict[str, str]],
) -> Dict[str, BaseConnector]:
    """
    Create all connectors for a tenant.
    
    Args:
        tenant_id: Tenant identifier
        credentials_by_type: Mapping of connector type to credentials
        
    Returns:
        Dict of connector type to connector instance
    """
    connectors = {}
    
    for connector_type, credentials in credentials_by_type.items():
        try:
            connector = await get_connector_instance(
                connector_type=connector_type,
                tenant_id=tenant_id,
                credentials=credentials,
            )
            if connector:
                connectors[connector_type] = connector
        except Exception as e:
            logger.error(f"Failed to create {connector_type} for tenant {tenant_id}: {e}")
    
    return connectors


def get_connector_metadata(connector_type: str) -> Optional[Dict[str, Any]]:
    """
    Get metadata for a connector type.
    
    Args:
        connector_type: Type of connector
        
    Returns:
        Metadata dict or None
    """
    from core.models.connector import ConnectorMetadata
    
    all_metadata = ConnectorMetadata.get_all_metadata()
    
    for meta in all_metadata:
        if meta.type.value == connector_type:
            return {
                "type": meta.type.value,
                "display_name": meta.display_name,
                "description": meta.description,
                "provider": meta.provider,
                "capabilities": [c.value for c in meta.capabilities],
                "auth_type": meta.auth_type,
            }
    
    return None


def list_supported_connectors() -> list:
    """
    Get list of all supported connector types.
    
    Returns:
        List of connector type strings
    """
    return ConnectorRegistry.available_types()