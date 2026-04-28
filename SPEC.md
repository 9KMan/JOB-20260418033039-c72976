# SPEC.md — Perceive Now Connector Integrations

## 1. Project Overview

**Project:** Perceive Now — Enterprise Connector Integrations (PNOS)
**Client:** Perceive Now
**Budget:** $700 (fixed)
**GitHub Repo:** https://github.com/9KMan/JOB-20260418033039-c72976

## 2. Job Summary

Build connector integrations for Perceive Now's AI Operating System (PNOS) — an enterprise AI platform that orchestrates workflows across Microsoft 365, Google Workspace, Slack, and SAP. The connectors must handle OAuth 2.0 authentication, async data ingestion, webhooks, and multi-tenant architecture.

## 3. Technical Stack

- **Language:** Python 3.11+
- **Framework:** FastAPI (async)
- **Auth:** OAuth 2.0 (Authorization Code + Refresh Token)
- **Databases:** PostgreSQL, MongoDB
- **Cloud:** Azure
- **APIs:** Microsoft Graph, Google APIs, Slack API
- **Async:** asyncio, background workers
- **Patterns:** Webhooks, event-driven, retry with exponential backoff

## 4. Architecture

```
pnconnect/
├── connectors/
│   ├── base.py          # Abstract base connector class
│   ├── microsoft.py     # Microsoft Graph (OneDrive, Outlook, SharePoint)
│   ├── google.py        # Google Drive, Gmail
│   ├── slack.py         # Slack Web API
│   └── sap.py           # SAP ERP (optional/mocked)
├── auth/
│   ├── oauth.py         # OAuth 2.0 flow manager
│   └── tokens.py        # Token storage + refresh logic
├── models/
│   ├── documents.py     # Normalized document models
│   ├── users.py         # User/identity models
│   └── webhooks.py      # Webhook event models
├── api/
│   ├── routes.py        # FastAPI route definitions
│   ├── webhooks.py      # Webhook receiver endpoints
│   └── health.py        # Health check + status
├── workers/
│   ├── sync.py          # Background sync workers
│   └── tasks.py         # Celery/asyncio tasks
├── db/
│   ├── postgres.py      # PostgreSQL connection + models
│   └── mongo.py         # MongoDB connection + collections
├── tests/
│   ├── test_connectors.py
│   ├── test_auth.py
│   └── test_api.py
├── README.md
├── requirements.txt
├── docker-compose.yml
└── .env.example
```

## 5. Connector Requirements

### 5.1 Base Connector (`base.py`)
- Abstract class `Connector` with:
  - `authenticate()` — OAuth flow
  - `list_resources()` — paginated listing
  - `get_resource(id)` — single resource fetch
  - `watch(changes)` — change notification handler
- Token refresh on 401 → automatic retry
- Rate limit handling (429 → wait + retry with backoff)

### 5.2 Microsoft Graph Connector
- **Scopes:** `Files.Read.All`, `Mail.Read`, `Sites.Read.All`, `User.Read`
- **Endpoints:**
  - `GET /me/drive/root/children` — OneDrive files
  - `GET /me/mailFolders/inbox/messages` — Outlook emails
  - `GET /sites/root/lists` — SharePoint lists
- **Webhook:** Subscribe to `/me/drive/root` and `/me/mail` changes

### 5.3 Google API Connector
- **Scopes:** `https://www.googleapis.com/auth/drive.readonly`, `gmail.readonly`
- **Endpoints:**
  - `GET /files` — Google Drive files
  - `GET /messages` — Gmail messages
- **Webhook:** Google Pub/Sub push notifications

### 5.4 Slack Connector
- **Scopes:** `channels:read`, `chat:write`, `files:read`
- **Endpoints:**
  - `conversations.list` — list channels
  - `files.list` — shared files
  - `chat.postMessage` — post messages
- **Webhook:** Slack Events API via ngrok/localtunnel

### 5.5 SAP Connector (Simplified)
- REST API client for SAP S/4HANA OData services
- Material master, vendor, and invoice data
- Mocked for demo purposes

## 6. OAuth 2.0 Flow

```
1. User clicks "Connect [Service]"
2. Redirect to provider's OAuth consent screen
3. Callback receives `code` + `state`
4. Exchange code for access_token + refresh_token
5. Store encrypted tokens in PostgreSQL
6. Background job refreshes tokens before expiry
```

## 7. Webhook Event Handling

- Each connector exposes a `/webhooks/{provider}` endpoint
- Validate webhook signatures (HMAC-SHA256)
- Enqueue event to background queue (asyncio queue)
- Process events: sync changed resource, trigger workflows

## 8. Deliverables Checklist

- [ ] `pnconnect/` — complete Python package
- [ ] FastAPI app with health + status endpoints
- [ ] OAuth 2.0 manager (Microsoft + Google + Slack)
- [ ] Microsoft Graph connector (OneDrive + Outlook)
- [ ] Google API connector (Drive + Gmail)
- [ ] Slack connector
- [ ] Token refresh + storage in PostgreSQL
- [ ] Webhook endpoints with signature validation
- [ ] Async background sync workers
- [ ] PostgreSQL models (SQLAlchemy)
- [ ] MongoDB collections setup
- [ ] `requirements.txt` + `.env.example`
- [ ] `docker-compose.yml` (FastAPI + PostgreSQL + MongoDB)
- [ ] `README.md` with setup instructions
- [ ] Unit tests for connectors + auth

## 9. Non-Deliverables (Out of Scope)

- Frontend UI
- SAP full integration (mock only)
- Production deployment to Azure
- Real-time LLM/AI workflow triggers

## 10. Success Criteria

1. FastAPI server starts with `uvicorn main:app`
2. OAuth flow completes for Microsoft, Google, and Slack
3. `GET /connectors/status` returns health of all connectors
4. Webhook endpoints receive and validate test payloads
5. Background sync discovers files/emails/messages from all three services
6. All unit tests pass (`pytest tests/ -v`)
