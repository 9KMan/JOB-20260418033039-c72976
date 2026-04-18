"""
Tenant repository for database operations.

Provides data access layer for tenant management with
audit logging and quota tracking.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select, update, delete, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_db_context
from db.models import TenantModel, AuditLogModel

logger = logging.getLogger(__name__)


class TenantRepository:
    """
    Repository for tenant database operations.
    
    Provides methods for creating, reading, updating, and deleting
    tenant records along with audit log management.
    """
    
    async def create(
        self,
        name: str,
        plan: str = "free",
        metadata: Dict = None,
        max_connectors: int = 5,
    ) -> TenantModel:
        """
        Create a new tenant.
        
        Args:
            name: Tenant name
            plan: Subscription plan
            metadata: Additional metadata
            max_connectors: Maximum allowed connectors
            
        Returns:
            Created TenantModel
        """
        async with get_db_context() as session:
            tenant = TenantModel(
                name=name,
                plan=plan,
                metadata=metadata or {},
                max_connectors=max_connectors,
            )
            
            session.add(tenant)
            await session.commit()
            await session.refresh(tenant)
            
            logger.info(f"Created tenant {tenant.id}: {name}")
            return tenant
    
    async def get_by_id(self, tenant_id: str) -> Optional[TenantModel]:
        """
        Get tenant by ID.
        
        Args:
            tenant_id: Tenant identifier
            
        Returns:
            TenantModel or None
        """
        async with get_db_context() as session:
            result = await session.execute(
                select(TenantModel).where(TenantModel.id == tenant_id)
            )
            return result.scalar_one_or_none()
    
    async def update(self, tenant: TenantModel) -> TenantModel:
        """
        Update a tenant.
        
        Args:
            tenant: TenantModel to update
            
        Returns:
            Updated TenantModel
        """
        async with get_db_context() as session:
            tenant.updated_at = datetime.utcnow()
            session.add(tenant)
            await session.commit()
            await session.refresh(tenant)
            return tenant
    
    async def delete(self, tenant_id: str) -> None:
        """
        Delete a tenant and all associated data.
        
        Args:
            tenant_id: Tenant identifier
        """
        async with get_db_context() as session:
            await session.execute(
                delete(TenantModel).where(TenantModel.id == tenant_id)
            )
            await session.commit()
            
            logger.info(f"Deleted tenant {tenant_id}")
    
    async def list_all(
        self,
        is_active: bool = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[TenantModel]:
        """
        List all tenants.
        
        Args:
            is_active: Optional filter by active status
            limit: Maximum results
            offset: Results to skip
            
        Returns:
            List of TenantModel
        """
        async with get_db_context() as session:
            query = select(TenantModel)
            
            if is_active is not None:
                query = query.where(TenantModel.is_active == is_active)
            
            query = query.order_by(TenantModel.created_at.desc()).limit(limit).offset(offset)
            
            result = await session.execute(query)
            return list(result.scalars().all())
    
    async def count_all(self, is_active: bool = None) -> int:
        """
        Count all tenants.
        
        Args:
            is_active: Optional filter by active status
            
        Returns:
            Count of tenants
        """
        async with get_db_context() as session:
            query = select(func.count(TenantModel.id))
            
            if is_active is not None:
                query = query.where(TenantModel.is_active == is_active)
            
            result = await session.execute(query)
            return result.scalar_one()
    
    async def update_plan(self, tenant_id: str, plan: str) -> None:
        """
        Update tenant subscription plan.
        
        Args:
            tenant_id: Tenant identifier
            plan: New plan
        """
        async with get_db_context() as session:
            await session.execute(
                update(TenantModel)
                .where(TenantModel.id == tenant_id)
                .values(plan=plan, updated_at=datetime.utcnow())
            )
            await session.commit()
    
    async def update_max_connectors(self, tenant_id: str, max_connectors: int) -> None:
        """
        Update tenant connector limit.
        
        Args:
            tenant_id: Tenant identifier
            max_connectors: New maximum
        """
        async with get_db_context() as session:
            await session.execute(
                update(TenantModel)
                .where(TenantModel.id == tenant_id)
                .values(max_connectors=max_connectors, updated_at=datetime.utcnow())
            )
            await session.commit()
    
    async def set_active(self, tenant_id: str, is_active: bool) -> None:
        """
        Activate or deactivate a tenant.
        
        Args:
            tenant_id: Tenant identifier
            is_active: New active status
        """
        async with get_db_context() as session:
            await session.execute(
                update(TenantModel)
                .where(TenantModel.id == tenant_id)
                .values(is_active=is_active, updated_at=datetime.utcnow())
            )
            await session.commit()


class AuditLogRepository:
    """
    Repository for audit log operations.
    
    Provides methods for creating and querying audit logs
    with proper filtering and pagination.
    """
    
    async def create(
        self,
        tenant_id: str,
        action: str,
        description: str,
        severity: str = "info",
        user_id: str = None,
        resource_type: str = None,
        resource_id: str = None,
        connector_type: str = None,
        request_method: str = None,
        request_path: str = None,
        request_body: Dict = None,
        response_status: int = None,
        ip_address: str = None,
        user_agent: str = None,
        correlation_id: str = None,
        success: bool = True,
        error_message: str = None,
        duration_ms: int = None,
        metadata: Dict = None,
    ) -> AuditLogModel:
        """
        Create an audit log entry.
        
        Args:
            tenant_id: Tenant identifier
            action: Audit action type
            description: Human-readable description
            severity: Event severity
            user_id: User who performed action
            resource_type: Type of affected resource
            resource_id: ID of affected resource
            connector_type: Connector type if applicable
            request_method: HTTP method
            request_path: API endpoint path
            request_body: Request body
            response_status: HTTP response status
            ip_address: Client IP
            user_agent: Client user agent
            correlation_id: Request correlation ID
            success: Whether action succeeded
            error_message: Error message if failed
            duration_ms: Operation duration
            metadata: Additional metadata
            
        Returns:
            Created AuditLogModel
        """
        async with get_db_context() as session:
            log = AuditLogModel(
                tenant_id=tenant_id,
                action=action,
                severity=severity,
                user_id=user_id,
                resource_type=resource_type,
                resource_id=resource_id,
                connector_type=connector_type,
                description=description,
                request_method=request_method,
                request_path=request_path,
                request_body=request_body,
                response_status=response_status,
                ip_address=ip_address,
                user_agent=user_agent,
                correlation_id=correlation_id,
                success=success,
                error_message=error_message,
                duration_ms=duration_ms,
                metadata=metadata or {},
            )
            
            session.add(log)
            await session.commit()
            await session.refresh(log)
            
            return log
    
    async def get_by_tenant(
        self,
        tenant_id: str,
        action: str = None,
        resource_type: str = None,
        start_date: datetime = None,
        end_date: datetime = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[AuditLogModel]:
        """
        Get audit logs for a tenant with filtering.
        
        Args:
            tenant_id: Tenant identifier
            action: Optional action filter
            resource_type: Optional resource type filter
            start_date: Optional start date
            end_date: Optional end date
            limit: Maximum results
            offset: Results to skip
            
        Returns:
            List of AuditLogModel
        """
        async with get_db_context() as session:
            query = select(AuditLogModel).where(AuditLogModel.tenant_id == tenant_id)
            
            if action:
                query = query.where(AuditLogModel.action == action)
            if resource_type:
                query = query.where(AuditLogModel.resource_type == resource_type)
            if start_date:
                query = query.where(AuditLogModel.created_at >= start_date)
            if end_date:
                query = query.where(AuditLogModel.created_at <= end_date)
            
            query = query.order_by(AuditLogModel.created_at.desc()).limit(limit).offset(offset)
            
            result = await session.execute(query)
            return list(result.scalars().all())
    
    async def get_by_correlation_id(
        self,
        correlation_id: str,
    ) -> List[AuditLogModel]:
        """
        Get all audit logs for a correlation ID.
        
        Args:
            correlation_id: Request correlation identifier
            
        Returns:
            List of AuditLogModel
        """
        async with get_db_context() as session:
            result = await session.execute(
                select(AuditLogModel)
                .where(AuditLogModel.correlation_id == correlation_id)
                .order_by(AuditLogModel.created_at)
            )
            return list(result.scalars().all())
    
    async def count_by_tenant(
        self,
        tenant_id: str,
        action: str = None,
        start_date: datetime = None,
        end_date: datetime = None,
    ) -> int:
        """
        Count audit logs for a tenant.
        
        Args:
            tenant_id: Tenant identifier
            action: Optional action filter
            start_date: Optional start date
            end_date: Optional end date
            
        Returns:
            Count of matching logs
        """
        async with get_db_context() as session:
            query = select(func.count(AuditLogModel.id)).where(
                AuditLogModel.tenant_id == tenant_id
            )
            
            if action:
                query = query.where(AuditLogModel.action == action)
            if start_date:
                query = query.where(AuditLogModel.created_at >= start_date)
            if end_date:
                query = query.where(AuditLogModel.created_at <= end_date)
            
            result = await session.execute(query)
            return result.scalar_one()
    
    async def get_summary(
        self,
        tenant_id: str,
        days: int = 7,
    ) -> Dict:
        """
        Get audit log summary statistics.
        
        Args:
            tenant_id: Tenant identifier
            days: Number of days to include
            
        Returns:
            Summary dictionary with counts by action and severity
        """
        async with get_db_context() as session:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Get counts by action
            action_query = select(
                AuditLogModel.action,
                func.count(AuditLogModel.id)
            ).where(
                AuditLogModel.tenant_id == tenant_id,
                AuditLogModel.created_at >= start_date,
            ).group_by(AuditLogModel.action)
            
            action_result = await session.execute(action_query)
            by_action = {row[0]: row[1] for row in action_result.all()}
            
            # Get counts by severity
            severity_query = select(
                AuditLogModel.severity,
                func.count(AuditLogModel.id)
            ).where(
                AuditLogModel.tenant_id == tenant_id,
                AuditLogModel.created_at >= start_date,
            ).group_by(AuditLogModel.severity)
            
            severity_result = await session.execute(severity_query)
            by_severity = {row[0]: row[1] for row in severity_result.all()}
            
            # Get total and success rate
            total_query = select(
                func.count(AuditLogModel.id),
                func.sum(func.cast(AuditLogModel.success, Integer))
            ).where(
                AuditLogModel.tenant_id == tenant_id,
                AuditLogModel.created_at >= start_date,
            )
            
            total_result = await session.execute(total_query)
            total_row = total_result.one()
            total = total_row[0] or 0
            successful = total_row[1] or 0
            
            success_rate = (successful / total * 100) if total > 0 else 0
            
            return {
                "total_events": total,
                "by_action": by_action,
                "by_severity": by_severity,
                "success_rate": success_rate,
                "period_start": start_date.isoformat(),
                "period_end": datetime.utcnow().isoformat(),
            }