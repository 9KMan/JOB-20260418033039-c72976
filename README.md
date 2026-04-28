# Perceive Now Connector Service (PNOS)

Enterprise Connector Integrations for Perceive Now's AI Operating System.

## Overview

PNOS Connector Service provides secure, scalable integrations with Microsoft 365, Google Workspace, Slack, and SAP. Built with FastAPI, it handles OAuth 2.0 authentication, async data ingestion, webhooks, and multi-tenant architecture.

## Features

- **Microsoft Graph Integration**: OneDrive, Outlook, SharePoint
- **Google API Integration**: Drive, Gmail
- **Slack Integration**: Channels, Messages, Files
- **SAP ERP Integration** (mocked): Materials, Vendors, Invoices
- **OAuth 2.0 Authentication**: Secure token management with automatic refresh
- **Webhook Support**: Event-driven workflows with signature validation
- **Async Background Sync**: Efficient data synchronization with rate limit handling
- **Multi-tenant Architecture**: Secure isolation of user data

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 16+
- MongoDB 7+
- Redis 7+

### Installation

```bash
# Clone the repository
git clone https://github.com/9KMan/JOB-20260418033039-c72976.git
cd JOB-20260418033039-c72976

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp .env.example .env

# Configure your OAuth credentials in .env
```

### Running with Docker Compose

```bash
docker-compose up -d
```

### Running Locally

```bash
# Initialize databases (first time)
python -c "from pnconnect.db.postgres import init_db; init_db()"
python -c "from pnconnect.db.mongo import init_mongo; init_mongo()"

# Start the server
uvicorn main:app --reload
```

## API Endpoints

### Health Check
- `GET /health` - Service health status
- `GET /health/ready` - Readiness probe
- `GET /health/live` - Liveness probe

### Connector Management
- `GET /api/v1/connectors/status` - Get all connector statuses
- `POST /api/v1/connectors/{provider}/auth` - Initiate OAuth flow
- `POST /api/v1/connectors/{provider}/callback` - Handle OAuth callback
- `GET /api/v1/connectors/{provider}/resources/{type}` - List resources
- `GET /api/v1/connectors/{provider}/resources/{type}/{id}` - Get single resource

### Webhooks
- `POST /webhooks/{provider}` - Webhook endpoint for all providers

## Supported Connectors

| Provider | Resources | OAuth Scopes |
|----------|-----------|--------------|
| Microsoft Graph | OneDrive, Outlook, SharePoint | Files.Read.All, Mail.Read, Sites.Read.All |
| Google APIs | Drive, Gmail | drive.readonly, gmail.readonly |
| Slack | Channels, Files, Messages | channels:read, chat:write, files:read |
| SAP | Materials, Vendors, Invoices | Client Credentials |

## Configuration

Configure OAuth credentials in `.env`:

```env
MICROSOFT_CLIENT_ID=your_client_id
MICROSOFT_CLIENT_SECRET=your_client_secret
MICROSOFT_TENANT_ID=your_tenant_id

GOOGLE_CLIENT_ID=your_client_id
GOOGLE_CLIENT_SECRET=your_client_secret

SLACK_CLIENT_ID=your_client_id
SLACK_CLIENT_SECRET=your_client_secret
```

## Development

### Running Tests

```bash
pytest tests/ -v
```

### Code Structure

```
pnconnect/
├── connectors/     # Provider-specific connector implementations
├── auth/           # OAuth 2.0 and token management
├── models/         # Pydantic models and data structures
├── api/            # FastAPI route handlers
├── workers/        # Background sync and task processing
├── db/             # Database connections (PostgreSQL, MongoDB)
└── tests/          # Unit and integration tests
```

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Client    │────▶│   FastAPI   │────▶│  Connectors │
└─────────────┘     │   Service   │     └─────────────┘
                    │             │            │
                    │  ┌───────┐  │     ┌─────────────┐
                    │  │Workers│  │────▶│  PostgreSQL │
                    │  └───────┘  │     └─────────────┘
                    │             │            │
                    │  ┌───────┐  │     ┌─────────────┐
                    │  │ Tasks │  │────▶│   MongoDB    │
                    │  └───────┘  │     └─────────────┘
                    └─────────────┘
```

## License

MIT License