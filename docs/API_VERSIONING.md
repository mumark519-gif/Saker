# Falcon API versioning

The public browser/API boundary is `/api/v1/*`. The application internally normalizes `/api` away so deployment routing can remain simple.

Authentication supports normal bearer JWT access tokens and `falcon_...` API keys. API keys are stored hashed and are never returned after creation.

Core namespaces include:

- `/api/v1/chat`, `/api/v1/chats`
- `/api/v1/agents/*`
- `/api/v1/research/*`
- `/api/v1/files/*`
- `/api/v1/projects/*`
- `/api/v1/tasks/*`
- `/api/v1/commercial/*`
- `/api/v1/billing/*`
- `/api/v1/account/*`
- `/api/v1/system/*`

The same platform is used by the web client, CLI and SDKs.
