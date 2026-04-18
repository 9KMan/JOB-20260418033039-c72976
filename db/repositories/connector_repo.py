"""
Connector repository for database operations.

Provides data access layer for connector CRUD operations
with tenant isolation.
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import select, update, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_db_context
from db.models import ConnectorModel

logger = logging.getLogger(__name__)


class ConnectorRepository:
    """
    Repository for connector database operations.
    
    Provides methods for creating, reading, updating, and deleting
    connector registrations with proper tenant isolation.
    """
    
    @staticmethod
    async def _encrypt_credentials(credentials: Dict[str, str]) -> str:
        """Encrypt credentials for storage. In production, use proper encryption."""
        import json
        import base64
        
        # Simple encoding for demo - in production use proper encryption (e.g., Fernet)
        credentials_json = json.dumps(credentials)
        encoded = base64.b64encode(credentials_json.encode()).decode()
        return encoded
    
    @staticmethod
    def _decrypt_credentials(encrypted: str) -> Dict[str, str]:
        """Decrypt credentials from storage."""
        import json
        import base64
        
        if not encrypted:
            return {}
        
        try:
            decoded = base64.b64decode(encrypted.encode()).decode()
            return json.loads(decoded)
        except Exception:
            return {}
    
    async def create(
        self,
        tenant_id: str,
        connector_type: str,
        name: str,
        credentials: Dict[str, str],
        config: Dict = None,
    ) -> ConnectorModel:
        """
        Create a new connector registration.
        
        Args:
            tenant_id: Owner tenant ID
            connector_type: Type of connector
            name: Human-readable name
            credentials: OAuth tokens or API keys
            config: Additional configuration
            
        Returns:
            Created ConnectorModel
        """
        async with get_db_context() as session:
            connector = ConnectorModel(
                tenant_id=tenant_id,
                connector_type=connector_type,
                name=name,
                credentials_encrypted=await self._encrypt_credentials(credentials),
                config=config or {},
                status="pending",
            )
            
            session.add(connector)
            await session.commit()
            await session.refresh(connector)
            
            logger.info(f"Created connector {connector.id} for tenant {tenant_id}")
            return connector
    
    async def get_by_id(self, connector_id: str) -> Optional[ConnectorModel]:
        """
        Get connector by ID.
        
        Args:
            connector_id: Connector identifier
            
        Returns:
            ConnectorModel or None
        """
        async with get_db_context() as session:
            result = await session.execute(
                select(ConnectorModel).where(ConnectorModel.id == connector_id)
            )
            return result.scalar_one_or_none()
    
    async def get_by_id_and_tenant(
        self,
        connector_id: str,
        tenant_id: str,
    ) -> Optional[ConnectorModel]:
        """
        Get connector by ID with tenant verification.
        
        Args:
            connector_id: Connector identifier
            tenant_id: Tenant identifier for isolation
            
        Returns:
            ConnectorModel or None
        """
        async with get_db_context() as session:
            result = await session.execute(
                select(ConnectorModel).where(
                    ConnectorModel.id == connector_id,
                    ConnectorModel.tenant_id == tenant_id,
                )
            )
            return result.scalar_one_or_none()
    
    async def get_by_tenant_and_type(
        self,
        tenant_id: str,
        connector_type: str,
    ) -> Optional[ConnectorModel]:
        """
        Get existing connector of same type for tenant.
        
        Args:
            tenant_id: Tenant identifier
            connector_type: Connector type
            
        Returns:
            ConnectorModel or None
        """
        async with get_db_context() as session:
            result = await session.execute(
                select(ConnectorModel).where(
                    ConnectorModel.tenant_id == tenant_id,
                    ConnectorModel.connector_type == connector_type,
                )
            )
            return result.scalar_one_or_none()
    
    async def list_by_tenant(
        self,
        tenant_id: str,
        connector_type: str = None,
        status: str = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Dict]:
        """
        List connectors for a tenant with filtering.
        
        Args:
            tenant_id: Tenant identifier
            connector_type: Optional type filter
            status: Optional status filter
            limit: Maximum results
            offset: Results to skip
            
        Returns:
            List of connector dictionaries
        """
        async with get_db_context() as session:
            query = select(ConnectorModel).where(ConnectorModel.tenant_id == tenant_id)
            
            if connector_type:
                query = query.where(ConnectorModel.connector_type == connector_type)
            if status:
                query = query.where(ConnectorModel.status == status)
            
            query = query.order_by(ConnectorModel.created_at.desc()).limit(limit).offset(offset)
            
            result = await session.execute(query)
            connectors = result.scalars().all()
            
            return [c.to_dict() for c in connectors]
    
    async def count_by_tenant(
        self,
        tenant_id: str,
        connector_type: str = None,
        status: str = None,
    ) -> int:
        """
        Count connectors for a tenant.
        
        Args:
            tenant_id: Tenant identifier
            connector_type: Optional type filter
            status: Optional status filter
            
        Returns:
            Count of matching connectors
        """
        async with get_db_context() as session:
            query = select(func.count(ConnectorModel.id)).where(
                ConnectorModel.tenant_id == tenant_id
            )
            
            if connector_type:
                query = query.where(ConnectorModel.connector_type == connector_type)
            if status:
                query = query.where(ConnectorModel.status == status)
            
            result = await session.execute(query)
            return result.scalar_one()
    
    async def update(self, connector: ConnectorModel) -> ConnectorModel:
        """
        Update a connector.
        
        Args:
            connector: ConnectorModel to update
            
        Returns:
            Updated ConnectorModel
        """
        async with get_db_context() as session:
            connector.updated_at = datetime.utcnow()
            session.add(connector)
            await session.commit()
            await session.refresh(connector)
            return connector
    
    async def update_status(
        self,
        connector_id: str,
        status: str,
        error_message: str = None,
    ) -> None:
        """
        Update connector status.
        
        Args:
            connector_id: Connector identifier
            status: New status
            error_message: Optional error message
        """
        async with get_db_context() as session:
            values = {
                "status": status,
                "updated_at": datetime.utcnow(),
            }
            if error_message is not None:
                values["error_message"] = error_message
            
            await session.execute(
                update(ConnectorModel)
                .where(ConnectorModel.id == connector_id)
                .values(**values)
            )
            await session.commit()
    
    async def update_credentials(
        self,
        connector_id: str,
        credentials: Dict[str, str],
    ) -> None:
        """
        Update connector credentials.
        
        Args:
            connector_id: Connector identifier
            credentials: New credentials
        """
        async with get_db_context() as session:
            await session.execute(
                update(ConnectorModel)
                .where(ConnectorModel.id == connector_id)
                .values(
                    credentials_encrypted=await self._encrypt_credentials(credentials),
                    updated_at=datetime.utcnow(),
                )
            )
            await session.commit()
    
    async def update_heartbeat(self, connector_id: str) -> None:
        """
        Update connector last heartbeat timestamp.
        
        Args:
            connector_id: Connector identifier
        """
        async with get_db_context() as session:
            await session.execute(
                update(ConnectorModel)
                .where(ConnectorModel.id == connector_id)
                .values(
                    last_heartbeat=datetime.utcnow(),
                    error_message=None,
                )
            )
            await session.commit()
    
    async def delete(self, connector_id: str) -> None:
        """
        Delete a connector.
        
        Args:
            connector_id: Connector identifier
        """
        async with get_db_context() as session:
            await session.execute(
                delete(ConnectorModel).where(ConnectorModel.id == connector_id)
            )
            await session.commit()
            
            logger.info(f"Deleted connector {connector_id}")
    
    async def get_credentials(self, connector_id: str) -> Optional[Dict[str, str]]:
        """
        Get decrypted credentials for a connector.
        
        Args:
            connector_id: Connector identifier
            
        Returns:
            Credentials dict or None
        """
        connector = await self.get_by_id(connector_id)
        if connector:
            return self._decrypt_credentials(connector.credentials_encrypted)
        return None
    
    async def get_all_for_webhook(self, tenant_id: str, source: str) -> List[ConnectorModel]:
        """
        Get all connectors that have webhook capability for a source.
        
        Args:
            tenant_id: Tenant identifier
            source: Webhook source (microsoft, google, slack)
            
        Returns:
            List of ConnectorModel with webhook capability
        """
        async with get_db_context() as session:
            # Map source to connector types
            type_map = {
                "microsoft": ["microsoft_onedrive", "microsoft_outlook", "microsoft_sharepoint"],
                "google": ["google_drive", "google_gmail"],
                "slack": ["slack"],
            }
            
            connector_types = type_map.get(source, [])
            if not connector_types:
                return []
            
            query = select(ConnectorModel).where(
                ConnectorModel.tenant_id == tenant_id,
                ConnectorModel.connector_type.in_(connector_types),
                ConnectorModel.status == "connected",
            )
            
            result = await session.execute(query)
            return list(result.scalars().all())