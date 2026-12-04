# Launching Saker

What's left to take Saker Work and Saker Code public. The code is ready to deploy; these steps are accounts, approvals and paperwork that only the company can do. They're in order, because several depend on earlier ones.

Costs and timelines are estimates from research in December 2026. Check each provider's current terms before you commit.

## 1. Clear the name (week 0)

There are several live US trademarks for **SAKER**, and one appears to belong to a software company (Bitscape LLC, saker.io, serial 88173229). "Falcon" also collides with the well-known Falcon AI models.

- Hire a US trademark attorney for a knockout search and full search ($300–$1,000) before buying domains or printing anything.
- If the name is clear, file in class 9 (software) and class 42 (SaaS) on an intent-to-use basis. Because you're based in Pakistan, USPTO requires a US-licensed attorney to file.
- Use something like "Falcon Labs Inc." as the legal name and keep Saker as the product brand.
- If you have to rename, the product name lives in `work/frontend/src/work/brand.ts` and `code/apps/web/src/brand.ts`.

## 2. Form the company (week 1)

- **Delaware C-Corp through Stripe Atlas** ($500, then $100/year for the registered agent). It's what investors expect.
- Without an SSN, the EIN takes 10–40 business days after incorporation. Atlas files it and your 83(b).
- Present Saker as venture-scale SaaS; Atlas reviews applications.
- No BOI filing is required for US companies (FinCEN rule, August 2026).
- **Every year:** Delaware franchise tax and $50 report by March 1 (use the assumed-par-value method, $175–$400), and federal Form 1120 with **Form 5472** by April 15. The penalty for missing Form 5472 is $25,000, so hire a CPA ($500–$1,500).

## 3. Banking (weeks 1–6, the hardest step)

Mercury, Relay, Wise USD details, Airwallex and Brex don't accept owners who live in Pakistan. Plan around that:

- **Payoneer** supports Pakistan and withdraws to HBL. Use it to receive payouts.
- **A US bank account opened in person** (Chase, Bank of America, Wells Fargo) during a US visit is the durable fix.
- **A US-resident officer or co-founder** who controls the account opens up most options.
- Keep two payout routes; accounts can be frozen without warning.

## 4. Take payments (weeks 2–6)

Use a **merchant of record**. It collects sales tax and VAT for you and doesn't need a US bank account.

- **Paddle** is built in: flat 5% + 50¢, pays out by wire or Payoneer, accepts sellers based in Pakistan. Approval can take a few weeks, so apply early. Setup steps are in `deploy/README.md`.
- Keep **Polar** as a backup if Paddle declines (it would need a small adapter in `payments.py`). Avoid Lemon Squeezy (closing) and Dodo Payments (no Pakistan merchants).
- Stripe can replace Paddle once the US company and bank account exist; only `payments.py` and the checkout page change.
- One Saker plan covers both products, sold through **Paddle** at one worldwide price. Checkout lives in Saker Code (`code/apps/api/app/services/payments.py`), and Saker Work reads each person's plan from it by verified email. Setup steps are in `deploy/README.md`. Paddle pays out monthly, so keep enough in the bank to cover about six weeks of model and hosting bills.

## 5. Domain and email (week 1)

- Buy the domain once the name is cleared (`.com` if possible, `.ai` is fine).
- Set up Google Workspace for `support@`, `privacy@` and `security@`. The website already links to these; change them with the `VITE_SAKER_*_EMAIL` settings.
- Send product email from a subdomain through Resend or Postmark, with SPF, DKIM and DMARC (start at `p=none`).

## 6. AI model accounts (week 1)

- Open API accounts with Anthropic, OpenAI and Google under the company. Pakistan and the US are supported regions. Check xAI's country list before using it.
- Prepay a few hundred dollars to move up rate-limit tiers before launch, and apply for startup credits.
- **Production won't start without at least one model key** (`ANTHROPIC_API_KEY` is the default). This is deliberate: Saker never answers users with template text.
- Model costs will be far larger than hosting. Credits are pegged to list price (10,000 credits = $1) and each Work task is capped at $0.75, counting as 1 to 5 tasks by what it used, so a fully used plan still covers its model costs (`code/tests/test_pricing_margins.py` checks this). Measure real cost per verified task in the first month and adjust allowances.

## 7. Legal pages (weeks 2–6)

The website now has Terms, Privacy, Acceptable Use, Subprocessors, Security and Contact pages written to match how Saker works, including Google's "Limited Use" wording.

- **Have a lawyer review them** before launch ($500–$2,000).
- Fill in the real hosting, sandbox, payments and email providers on the Subprocessors page (`code/apps/web/src/pages/marketing/LegalPages.tsx`).
- Business customers will ask for a DPA; get a template reviewed at the same time.

## 8. Google verification (weeks 3–9)

Saker asks only for **gmail.send, calendar.events and drive.file** by default. These need Google's OAuth verification but **not** the paid CASA assessment.

- In Google Cloud Console, set up the OAuth consent screen with your verified domain, homepage, privacy policy link and a demo video for each permission.
- Verification takes about 2–6 weeks. Until then, up to 100 test users can connect.
- **Inbox reading and full Drive search** need restricted scopes and a CASA assessment ($500–$4,500 a year, 4–12 weeks). Start it once people ask for inbox features, then set `GOOGLE_RESTRICTED_SCOPES=true`.

## 9. Hosting (weeks 2–8)

**Recommended: one Linux server running the whole stack with Docker Compose** (`deploy/`). It's the cheapest option and the only one where Saker Code's proof of done works out of the box, because agent tests run in locked-down containers through the server's Docker. Railway and similar platforms can't start containers, so every Code proof would say "could not run the check".

| Service | Suggested | Estimated cost |
| --- | --- | --- |
| Server | Hetzner CPX31/CCX23 or DigitalOcean (4 vCPU, 8 GB RAM, 160 GB disk), Ubuntu 24.04 with Docker | $15–$50/month |
| Backups | Daily `pg_dumpall` copied to object storage (Hetzner Storage Box, Backblaze B2) | $3–$10/month |
| Email | Resend or Postmark (SMTP settings) | $0–$20/month |
| Monitoring | Sentry for errors (`SENTRY_DSN`), Better Stack for uptime | $0–$50/month |

Steps: [`deploy/README.md`](deploy/README.md). Migrations run automatically on start. When you outgrow one server, move agent tests to a dedicated sandbox machine or a hosted sandbox (E2B, Daytona, Modal) so user code never shares a host with the app.

## 10. Desktop app (weeks 4–10, can wait until after launch)

- Apple Developer Program as an organization ($99/year; get a free D-U-N-S number first).
- Windows: buy an OV code-signing certificate (about $99–$400/year). Azure Trusted Signing needs three years of company tax history, so it isn't available yet. Expect SmartScreen warnings until downloads build reputation.
- Linux needs no signing.
- The IDE is desktop-only. Installers for Windows, macOS and Linux are built by the "Saker Code Desktop Release" workflow: push a tag like `v0.1.0`, review the draft release, publish it, and set `SAKER_DESKTOP_RELEASES_URL` so the Download page links to it. Unsigned builds work but show warnings until certificates are added.

## 11. Trust (before launch, then months 6–9)

- Before launch: a public status page, and the security page and `security@` inbox (already on the website).
- SOC 2: start when the first business customer asks. Vanta or Drata plus an auditor costs about $12k–$30k for Type I.

## 12. Launch (around week 12)

1. Private beta with 20–50 power users, recruited from people complaining about usage limits on other tools.
2. Make sure the first task a new user runs produces a shareable receipt within about two minutes.
3. Publish the pricing page with exact allowances and "tasks that fail verification are free".
4. Show HN with an open-source piece (for example, a receipt verifier), then Product Hunt a week later.
5. Publish a monthly proven-success-rate report. Keep the method honest: "verified" means evidence plus an independent check, not a guarantee the answer is right.

## Engineering still to do

None of these block launch:

- Desktop signing certificates in the release workflow (step 10).
- Desktop auto-update.
- A dedicated sandbox host for agent tests once you have many users (step 9).
- Agent test sandboxes have no network, so projects must include their dependencies (vendored or already installed) for tests to run. Adding a dependency-install step with a network allowlist is the next improvement.
- Run `python -m scripts.eval_tasks` (in `work/`) against production models before launch and publish the done-right rate.
