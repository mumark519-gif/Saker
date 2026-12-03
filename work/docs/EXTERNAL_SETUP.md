# Saker Work — External Setup Checklist

These are the items that cannot safely be completed inside the source archive because they depend on your accounts and cloud resources.

## Required provider credentials

- OpenAI / Anthropic / Gemini provider credentials for the models you enable.
- Tavily API key for live web research.
- GitHub OAuth/app credentials or token for repository operations.
- OAuth apps for Google Drive/Gmail, Microsoft 365, Slack, Notion, Linear/Jira and any additional connectors you activate.
- Payments: none in Work. Plans are sold through Paddle in Saker Code; set `SAKER_CODE_PUBLIC_URL` so upgrade buttons go there.

## AWS

1. RDS PostgreSQL: set the production `DATABASE_URL`.
2. ECS/Fargate: deploy the backend image and run `alembic upgrade head`.
3. S3: configure `FILE_STORAGE_BACKEND=s3`, bucket, prefix and AWS region.
4. CloudFront/ALB: route the browser API path to the backend and configure HTTPS.
5. Secrets Manager/SSM: inject production secrets instead of committing `.env`.
6. Configure CloudWatch logs, alarms and health checks.
7. Configure backups and database retention.

## Database

Run:

```bash
alembic upgrade head
```

The current migration chain ends at `0005_automations`.

## Frontend

```bash
cd frontend
npm install
npm run build
```

Set `VITE_API_URL` to the public versioned Falcon API when frontend and backend are hosted on different origins. For same-origin routing, `/api/v1` is the default.

## Scheduler worker

Automations are now persisted by Falcon. A production scheduler/worker still needs to claim enabled automations, calculate the next run, create an `AgentTask`, and execute it using the existing task service. This is intentionally left as deployment/runtime configuration rather than silently starting a fragile process-local scheduler inside every API replica.
