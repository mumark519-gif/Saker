# Deploying Saker

One host runs everything: the website, Saker Work and Saker Code, with HTTPS from Let's Encrypt.

## What you need

- A Linux server with Docker and Docker Compose (4 vCPU and 8 GB RAM is a comfortable start), for example Hetzner or DigitalOcean with Ubuntu 24.04. Use a whole server, not a platform like Railway: Saker Code runs agent tests in containers through the server's Docker, which those platforms don't allow.
- Three DNS records pointing at it: the site (`saker.llc`), `code.saker.llc` and `work.saker.llc`.
- At least one model provider key (Anthropic by default).

## First deploy

The quick way, on a fresh Ubuntu server as root:

```bash
git clone https://github.com/mumark519-gif/Saker.git /opt/saker && cd /opt/saker
bash deploy/install.sh
```

It installs Docker, adds swap, opens ports 22/80/443, asks for your domains and model key, generates every secret into `deploy/.env`, creates the workspaces folder and starts everything. Run it again after editing `deploy/.env` or pulling new code.

Prefer Railway? See `RAILWAY.md` (no proof-of-done sandbox there).

Or by hand:

```bash
git clone https://github.com/mumark519-gif/Saker.git && cd Saker
cp deploy/.env.example deploy/.env      # fill in every value
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Create the project folder once: `sudo mkdir -p /srv/saker/workspaces` (or set `SAKER_WORKSPACES_DIR`).

Generate the secrets with `openssl rand -hex 32` (one each for `POSTGRES_PASSWORD`, `WORK_SECRET_KEY`, `CODE_SECRET_KEY` and `SAKER_INTERNAL_TOKEN`).

Caddy requests certificates on first start. The first `up --build` also builds the test sandbox image (`saker-sandbox:local`).

## Agent test sandbox

Saker Code's proof of done runs each project's tests in a fresh container: no network, read-only file system except the project folder, no privileges, and limits on memory, CPU and processes (`SANDBOX_*` settings). `code-api` and `code-worker` start these containers through the host's Docker socket, so treat this server as dedicated to Saker. Tests can only use dependencies already in the project, because the sandbox has no network. Database migrations run automatically: Saker Work through the `work-migrate` service, Saker Code when `code-api` starts.

## One sign-in

People sign in once, on the Saker sign-in screen (served by Saker Work, with Google, GitHub and email). Opening Saker Code sends them there and back, already signed in, and the app switch in either app keeps them signed in. Signing out of one signs out of both. The two apps pass people between them with one-time links signed using `SAKER_INTERNAL_TOKEN`; each link lasts two minutes and works once. The compose file sets `SAKER_CODE_PUBLIC_URL` and `SAKER_WORK_URL` from your domains.

Google and GitHub sign-in are configured once, on Saker Work. The Saker Code desktop app keeps its own email sign-in for now.

## Billing

One Saker plan covers both products. Saker Code runs checkout and keeps the subscription (set `CODE_BILLING_PROVIDER=paddle` and the Paddle keys). Saker Work reads each person's plan from Saker Code by verified email over the internal network, using `SAKER_INTERNAL_TOKEN`. People must use the same verified email in both apps.

To turn on payments with Paddle (Paddle is the merchant of record: it charges customers, handles tax worldwide and pays you out by wire or Payoneer; it accepts sellers based in Pakistan):

1. Create a Paddle account and finish seller verification. Use **Sandbox** first (`PADDLE_ENVIRONMENT=sandbox`).
2. Catalog → Products: create Pro, Max, Ultra and Team, each with a monthly and a yearly price (Pro $20 / $200, Max $100 / $1,000, Ultra $200 / $2,000, Team $40 / $400 per seat). One price for every country. Put the `pri_...` IDs in `PADDLE_PRICE_PRO`, `PADDLE_PRICE_PRO_YEARLY`, `PADDLE_PRICE_MAX`, `PADDLE_PRICE_ULTRA`, and so on. (The Key plan is no longer sold; keep `PADDLE_PRICE_KEY*` only while old Key subscriptions renew.)
3. Checkout → Checkout settings: set the **default payment link** to `https://<SAKER_CODE_DOMAIN>/checkout` and approve that domain. That page opens Paddle's checkout.
4. Developer tools → Authentication: create an API key (`PADDLE_API_KEY`) and a client-side token (`PADDLE_CLIENT_TOKEN`).
5. Developer tools → Notifications: add `https://<SAKER_CODE_DOMAIN>/api/billing/webhook` for the `subscription.*` and `transaction.completed` events. Put its secret key in `PADDLE_WEBHOOK_SECRET`.
6. Set `CODE_BILLING_PROVIDER=paddle` and restart. Buy a plan with a Paddle test card, then switch to live values.

"Manage billing" in Saker opens Paddle's customer portal (change card, invoices, cancel). Cancelling keeps the plan until the paid period ends.

Until then, checkout and Manage billing show a clear "not available yet" message instead of failing silently.

## Images and video

Saker makes images with `OPENAI_API_KEY` (GPT Image, `gpt-image-2.5-sunburst` unless `SAKER_IMAGE_MODEL` says otherwise) and videos with `GOOGLE_API_KEY` (Gemini Omni Flash, `gemini-omni-1.1-flash` unless `SAKER_VIDEO_MODEL` says otherwise). Without a key, that tool simply isn't offered. Each result counts toward the person's plan at `SAKER_IMAGE_COST_USD` (default 0.08) and `SAKER_VIDEO_COST_720P_USD` / `_1080P_` / `_4K_` (defaults 2, 3 and 5); set them to your real prices.

## Slack

People can add Saker to their Slack workspace (Settings → Slack → Add to Slack) and mention @Saker in channels, threads and direct messages; it answers in the thread. You create the Slack app once:

1. At https://api.slack.com/apps choose Create New App → From a manifest, pick any workspace, and paste `deploy/slack-app-manifest.yml` (replace `work.saker.llc` if your Work domain is different).
2. Under Manage Distribution, turn on public distribution so other workspaces can add it.
3. From Basic Information, copy the Client ID, Client Secret and Signing Secret into `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET` and `SLACK_SIGNING_SECRET` on the Work service, and redeploy.

The events URL (`/api/v1/slack/events`) answers Slack's check on its own once the signing secret is set. Without these three, Settings → Slack says Slack isn't set up yet.

## Push notifications

Saker sends every notification (a task needs you, a task finished, Saker Care's brief and alerts) to the phones and computers where people turned it on in Settings → Notifications. It works in the Android app and in Chrome, Edge and Firefox. Make a key pair once and keep it: changing it turns notifications off on every device.

```bash
cd work && python -m scripts.vapid_keys   # prints VAPID_PUBLIC_KEY=... and VAPID_PRIVATE_KEY=...
```

Put both lines in `deploy/.env` and redeploy. Without them, the switch in Settings explains that notifications aren't set up yet.

## Updating

```bash
git pull
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

## Operations

- **Logs:** `docker compose -f deploy/docker-compose.yml logs -f work-api code-api`
- **Health:** `https://work.saker.llc/api/system/ready`, `https://code.saker.llc/ready`, and the public page at `https://saker.llc/status`
- **Backups:** back up the `postgres_data` volume daily, for example `docker compose exec postgres pg_dumpall -U saker | gzip > saker-$(date +%F).sql.gz`, and copy it off the server. Saker Work's restore procedure is in `work/docs/RUNBOOK.md`.
- **Errors:** set `SENTRY_DSN` to get error reports from both APIs (no request bodies or personal data are sent).
- **Scaling out:** each product also ships its own deployment files (`work/infra` for Kubernetes, Terraform and GCP; `RAILWAY.md` for Railway) when you outgrow one host. Agent tests need a host with Docker wherever you run them.

## Before going live

Work through [`LAUNCH.md`](../LAUNCH.md): legal review, Google verification, payments (Paddle), email, backups, and publishing the desktop installers.
