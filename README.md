# Connector Framework for PNOS (Platform Native Operating System)

A FastAPI-based connector integration framework providing unified access to multiple enterprise services including Microsoft 365, Google Workspace, Slack, Salesforce, HubSpot, and SAP.

## Features

- **Multi-Connector Support**: Microsoft (OneDrive, Outlook, SharePoint), Google (Drive, Gmail), Slack, Salesforce, HubSpot, SAP
- **OAuth2 Authentication**: Secure OAuth flows for Microsoft, Google, and Slack
- **Rate Limit Management**: Automatic retry with exponential backoff
- **Multi-Tenant Security**: Tenant isolation with audit logging
- **Webhook Support**: Real-time event handling from all connectors
- **Async Operations**: Full async/await support for high performance

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server
uvicorn app.main:app --reload

# Run with Alembic migrations
alembic upgrade head
```

## API Endpoints

### Connectors
- `GET /api/v1/connectors` - List all connectors
- `POST /api/v1/connectors` - Register a new connector
- `GET /api/v1/connectors/{id}` - Get connector details
- `DELETE /api/v1/connectors/{id}` - Remove a connector

### Webhooks
- `POST /api/v1/webhooks/microsoft` - Microsoft Graph webhooks
- `POST /api/v1/webhooks/google` - Google Workspace webhooks
- `POST /api/v1/webhooks/slack` - Slack event webhooks

### Health
- `GET /health` - Health check
- `GET /ready` - Readiness check

## Configuration

Environment variables:
- `DATABASE_URL` - PostgreSQL connection string
- `SECRET_KEY` - JWT signing key
- `MICROSOFT_CLIENT_ID` - Azure AD client ID
- `MICROSOFT_CLIENT_SECRET` - Azure AD client secret
- `GOOGLE_CLIENT_ID` - Google OAuth client ID
- `GOOGLE_CLIENT_SECRET` - Google OAuth client secret
- `SLACK_CLIENT_ID` - Slack app client ID
- `SLACK_CLIENT_SECRET` - Slack app client secret

## Architecture

```
app/
├── main.py           # FastAPI entry point
├── config.py         # Configuration management
└── api/
    ├── routes/       # API endpoint definitions
    └── dependencies.py

core/
├── auth/             # OAuth2 implementations
├── models/           # Pydantic data models
├── middleware/       # Audit and rate limiting
└── utils/            # Retry and rate limit utilities

connectors/           # Service-specific implementations
├── base.py           # Abstract base connector
├── microsoft/        # MS Graph API connectors
├── google/           # Google API connectors
└── slack/            # Slack API connectors

db/
├── database.py       # SQLAlchemy setup
├── models.py         # ORM models
└── repositories/     # Data access layer

webhooks/
├── handler.py        # Webhook dispatcher
└── handlers/         # Service-specific handlers
```

## License

Proprietary - PNOS AI Operating System