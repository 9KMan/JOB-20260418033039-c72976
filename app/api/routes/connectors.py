"""
Connector management API endpoints.

Provides REST API for managing connector registrations, authentication,
and operations across all supported services.
"""

import logging
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field

from app.api.dependencies import get_current_tenant, TenantContext
from core.models.connector import (
    ConnectorType,
    ConnectorStatus,
    ConnectorCreate,
    ConnectorUpdate,
    ConnectorResponse,
    ConnectorListResponse,
    ConnectorHealthResponse,
)
from connectors.base import ConnectorCapability, ConnectorResult
from db.repositories.connector_repo import ConnectorRepository
from db.repositories.tenant_repo import TenantRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/connectors", tags=["Connectors"])


class OperationResponse(BaseModel):
    """Generic operation response model."""
    success: bool
    message: str
    data: Optional[dict] = None


class BulkOperationRequest(BaseModel):
    """Request model for bulk connector operations."""
    connector_ids: List[str] = Field(..., min_length=1, max_length=50)
    operation: str = Field(..., pattern="^(connect|disconnect|refresh)$")


class BulkOperationResponse(BaseModel):
    """Response model for bulk operations."""
    total: int
    successful: int
    failed: int
    results: List[dict]


@router.get(
    "",
    response_model=ConnectorListResponse,
    summary="List all connectors",
    description="Retrieve all registered connectors for the current tenant."
)
async def list_connectors(
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
    connector_type: Optional[ConnectorType] = Query(
        None,
        description="Filter by connector type"
    ),
    status_filter: Optional[ConnectorStatus] = Query(
        None,
        alias="status",
        description="Filter by connector status"
    ),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> ConnectorListResponse:
    """
    List all connectors for the authenticated tenant.
    
    Supports filtering by type and status, with pagination.
    
    Args:
        tenant: Current tenant context from JWT token
        connector_type: Optional filter by connector type
        status_filter: Optional filter by status
        limit: Maximum number of results to return
        offset: Number of results to skip
        
    Returns:
        ConnectorListResponse with connectors and total count
    """
    repo = ConnectorRepository()
    connectors_data = await repo.list_by_tenant(
        tenant_id=tenant.tenant_id,
        connector_type=connector_type,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    
    total = await repo.count_by_tenant(
        tenant_id=tenant.tenant_id,
        connector_type=connector_type,
        status=status_filter,
    )
    
    return ConnectorListResponse(
        connectors=connectors_data,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ConnectorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new connector",
    description="Register and authenticate a new connector for the current tenant."
)
async def create_connector(
    connector_data: ConnectorCreate,
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> ConnectorResponse:
    """
    Register a new connector.
    
    Validates the connector configuration and establishes initial
    connection to verify authentication credentials.
    
    Args:
        connector_data: Connector registration data including type and credentials
        tenant: Current tenant context from JWT token
        
    Returns:
        Created connector with generated ID and status
    """
    logger.info(f"Creating connector {connector_data.connector_type} for tenant {tenant.tenant_id}")
    
    # Validate connector type is supported
    try:
        ConnectorType(connector_data.connector_type)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported connector type: {connector_data.connector_type}"
        )
    
    repo = ConnectorRepository()
    
    # Check for duplicate connector of same type for tenant
    existing = await repo.get_by_tenant_and_type(
        tenant_id=tenant.tenant_id,
        connector_type=connector_data.connector_type,
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Connector of type {connector_data.connector_type} already exists for this tenant"
        )
    
    # Create connector record
    connector = await repo.create(
        tenant_id=tenant.tenant_id,
        connector_type=connector_data.connector_type,
        name=connector_data.name,
        credentials=connector_data.credentials,
        config=connector_data.config or {},
    )
    
    # Attempt initial connection to validate credentials
    try:
        from connectors.factory import get_connector_instance
        connector_instance = await get_connector_instance(
            connector_type=connector_data.connector_type,
            tenant_id=tenant.tenant_id,
            credentials=connector_data.credentials,
        )
        result = await connector_instance.connect()
        
        if result.success:
            await repo.update_status(connector.id, ConnectorStatus.CONNECTED)
            connector.status = ConnectorStatus.CONNECTED
        else:
            await repo.update_status(connector.id, ConnectorStatus.ERROR)
            connector.error_message = result.error
    except Exception as e:
        logger.warning(f"Initial connection failed for connector {connector.id}: {e}")
        await repo.update_status(connector.id, ConnectorStatus.ERROR)
        connector.status = ConnectorStatus.ERROR
        connector.error_message = str(e)
    
    return ConnectorResponse(**connector.to_dict())


@router.get(
    "/{connector_id}",
    response_model=ConnectorResponse,
    summary="Get connector details",
    description="Retrieve detailed information about a specific connector."
)
async def get_connector(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> ConnectorResponse:
    """
    Get connector by ID.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
        
    Returns:
        Connector details including status and capabilities
        
    Raises:
        HTTPException: If connector not found or access denied
    """
    repo = ConnectorRepository()
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    return ConnectorResponse(**connector.to_dict())


@router.patch(
    "/{connector_id}",
    response_model=ConnectorResponse,
    summary="Update connector configuration",
    description="Update connector credentials or configuration."
)
async def update_connector(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    update_data: ConnectorUpdate,
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> ConnectorResponse:
    """
    Update connector configuration.
    
    Args:
        connector_id: Unique connector identifier
        update_data: Fields to update
        tenant: Current tenant context from JWT token
        
    Returns:
        Updated connector details
    """
    repo = ConnectorRepository()
    
    # Verify connector exists and belongs to tenant
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    # Update fields
    if update_data.name is not None:
        connector.name = update_data.name
    if update_data.credentials is not None:
        connector.credentials = update_data.credentials
    if update_data.config is not None:
        connector.config = update_data.config
    
    updated = await repo.update(connector)
    return ConnectorResponse(**updated.to_dict())


@router.delete(
    "/{connector_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove connector",
    description="Disconnect and remove a connector registration."
)
async def delete_connector(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> None:
    """
    Delete a connector.
    
    Disconnects the connector and removes it from the system.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
    """
    repo = ConnectorRepository()
    
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    # Disconnect if connected
    if connector.status == ConnectorStatus.CONNECTED:
        try:
            from connectors.factory import get_connector_instance
            connector_instance = await get_connector_instance(
                connector_type=connector.connector_type,
                tenant_id=tenant.tenant_id,
                credentials=connector.credentials,
            )
            await connector_instance.disconnect()
        except Exception as e:
            logger.warning(f"Error disconnecting connector {connector_id}: {e}")
    
    await repo.delete(connector_id)


@router.post(
    "/{connector_id}/connect",
    response_model=OperationResponse,
    summary="Connect a connector",
    description="Establish connection to the external service."
)
async def connect_connector(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> OperationResponse:
    """
    Connect a connector.
    
    Establishes connection to the external service and validates
    that authentication is working properly.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
        
    Returns:
        OperationResult with success status and message
    """
    repo = ConnectorRepository()
    
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    try:
        from connectors.factory import get_connector_instance
        connector_instance = await get_connector_instance(
            connector_type=connector.connector_type,
            tenant_id=tenant.tenant_id,
            credentials=connector.credentials,
        )
        result = await connector_instance.connect()
        
        if result.success:
            await repo.update_status(connector_id, ConnectorStatus.CONNECTED)
            return OperationResponse(
                success=True,
                message="Connected successfully",
                data={"rate_limit_remaining": result.rate_limit_remaining}
            )
        else:
            await repo.update_status(connector_id, ConnectorStatus.ERROR)
            return OperationResponse(
                success=False,
                message=f"Connection failed: {result.error}"
            )
    except Exception as e:
        logger.error(f"Error connecting connector {connector_id}: {e}")
        await repo.update_status(connector_id, ConnectorStatus.ERROR)
        return OperationResponse(
            success=False,
            message=f"Connection error: {str(e)}"
        )


@router.post(
    "/{connector_id}/disconnect",
    response_model=OperationResponse,
    summary="Disconnect a connector",
    description="Close connection to the external service."
)
async def disconnect_connector(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> OperationResponse:
    """
    Disconnect a connector.
    
    Closes the connection to the external service but preserves
    the connector registration for reconnection later.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
        
    Returns:
        OperationResult with success status and message
    """
    repo = ConnectorRepository()
    
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    try:
        from connectors.factory import get_connector_instance
        connector_instance = await get_connector_instance(
            connector_type=connector.connector_type,
            tenant_id=tenant.tenant_id,
            credentials=connector.credentials,
        )
        result = await connector_instance.disconnect()
        
        if result.success:
            await repo.update_status(connector_id, ConnectorStatus.DISCONNECTED)
            return OperationResponse(
                success=True,
                message="Disconnected successfully"
            )
        else:
            return OperationResponse(
                success=False,
                message=f"Disconnect failed: {result.error}"
            )
    except Exception as e:
        logger.error(f"Error disconnecting connector {connector_id}: {e}")
        return OperationResponse(
            success=False,
            message=f"Disconnect error: {str(e)}"
        )


@router.post(
    "/{connector_id}/refresh",
    response_model=OperationResponse,
    summary="Refresh connector token",
    description="Refresh the authentication token for a connector."
)
async def refresh_connector_token(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> OperationResponse:
    """
    Refresh connector authentication token.
    
    Uses the connector's refresh token to obtain a new access token
    without requiring user re-authentication.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
        
    Returns:
        OperationResult with success status and new token info
    """
    repo = ConnectorRepository()
    
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    try:
        from connectors.factory import get_connector_instance
        connector_instance = await get_connector_instance(
            connector_type=connector.connector_type,
            tenant_id=tenant.tenant_id,
            credentials=connector.credentials,
        )
        result = await connector_instance.refresh_token()
        
        if result.success and result.data:
            # Update stored credentials with new tokens
            await repo.update_credentials(connector_id, result.data)
            return OperationResponse(
                success=True,
                message="Token refreshed successfully"
            )
        else:
            return OperationResponse(
                success=False,
                message=f"Token refresh failed: {result.error}"
            )
    except Exception as e:
        logger.error(f"Error refreshing token for connector {connector_id}: {e}")
        return OperationResponse(
            success=False,
            message=f"Token refresh error: {str(e)}"
        )


@router.get(
    "/{connector_id}/health",
    response_model=ConnectorHealthResponse,
    summary="Get connector health",
    description="Check the health status and rate limits of a connector."
)
async def get_connector_health(
    connector_id: Annotated[str, Path(..., description="Connector ID")],
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> ConnectorHealthResponse:
    """
    Get connector health status.
    
    Returns current connection status, rate limit information,
    and last successful operation timestamp.
    
    Args:
        connector_id: Unique connector identifier
        tenant: Current tenant context from JWT token
        
    Returns:
        ConnectorHealthResponse with health metrics
    """
    repo = ConnectorRepository()
    
    connector = await repo.get_by_id_and_tenant(
        connector_id=connector_id,
        tenant_id=tenant.tenant_id,
    )
    
    if not connector:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Connector {connector_id} not found"
        )
    
    rate_limit_status = {}
    if connector.status == ConnectorStatus.CONNECTED:
        try:
            from connectors.factory import get_connector_instance
            connector_instance = await get_connector_instance(
                connector_type=connector.connector_type,
                tenant_id=tenant.tenant_id,
                credentials=connector.credentials,
            )
            rate_limit_status = await connector_instance.get_rate_limit_status()
        except Exception as e:
            logger.warning(f"Error getting rate limit status for {connector_id}: {e}")
    
    return ConnectorHealthResponse(
        connector_id=connector_id,
        status=connector.status,
        last_heartbeat=connector.last_heartbeat,
        rate_limit_remaining=rate_limit_status.get("remaining"),
        rate_limit_limit=rate_limit_status.get("limit"),
        rate_limit_reset=rate_limit_status.get("reset"),
        error_message=connector.error_message,
    )


@router.post(
    "/bulk",
    response_model=BulkOperationResponse,
    summary="Bulk connector operations",
    description="Execute an operation on multiple connectors at once."
)
async def bulk_operation(
    request: BulkOperationRequest,
    tenant: Annotated[TenantContext, Depends(get_current_tenant)],
) -> BulkOperationResponse:
    """
    Execute bulk operations on connectors.
    
    Performs connect, disconnect, or refresh operations on
    multiple connectors in a single request.
    
    Args:
        request: Bulk operation request with connector IDs and operation
        tenant: Current tenant context from JWT token
        
    Returns:
        BulkOperationResponse with success/failure counts and results
    """
    results = []
    successful = 0
    failed = 0
    
    for connector_id in request.connector_ids:
        try:
            if request.operation == "connect":
                response = await connect_connector(connector_id, tenant)
            elif request.operation == "disconnect":
                response = await disconnect_connector(connector_id, tenant)
            elif request.operation == "refresh":
                response = await refresh_connector_token(connector_id, tenant)
            else:
                results.append({"connector_id": connector_id, "success": False, "error": "Unknown operation"})
                failed += 1
                continue
            
            results.append({
                "connector_id": connector_id,
                "success": response.success,
                "message": response.message,
            })
            if response.success:
                successful += 1
            else:
                failed += 1
        except Exception as e:
            results.append({
                "connector_id": connector_id,
                "success": False,
                "error": str(e),
            })
            failed += 1
    
    return BulkOperationResponse(
        total=len(request.connector_ids),
        successful=successful,
        failed=failed,
        results=results,
    )