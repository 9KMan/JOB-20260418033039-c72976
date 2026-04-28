pnconnect/
├── connectors/
│   ├── __init__.py
│   ├── base.py
│   ├── microsoft.py
│   ├── google.py
│   ├── slack.py
│   └── sap.py
├── auth/
│   ├── __init__.py
│   ├── oauth.py
│   └── tokens.py
├── models/
│   ├── __init__.py
│   ├── documents.py
│   ├── users.py
│   └── webhooks.py
├── api/
│   ├── __init__.py
│   ├── routes.py
│   ├── webhooks.py
│   └── health.py
├── workers/
│   ├── __init__.py
│   ├── sync.py
│   └── tasks.py
├── db/
│   ├── __init__.py
│   ├── postgres.py
│   └── mongo.py
├── tests/
│   ├── __init__.py
│   ├── test_connectors.py
│   ├── test_auth.py
│   └── test_api.py
├── main.py
├── requirements.txt
├── docker-compose.yml
├── .env.example
└── README.md