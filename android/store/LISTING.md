# Google Play listing

Everything to paste into Play Console (play.google.com/console) for `llc.saker.app`.

## Create app

App name: **Saker** · Default language: English (United States) · App · Free

## Main store listing

**Short description (max 80):**
Hand off a task — research, email, docs, files — and get it back done.

**Full description:**

Saker is an AI helper that finishes the work for you.

Tell Saker what you need and it does it: researches a topic across many sources and writes a clear answer with links, drafts emails and documents, builds slide decks and spreadsheets, turns files into summaries, and plans your day. Every task comes back with a proof receipt showing what was checked.

Two ways to work:
• Work: Saker finishes the task on its own and tells you when it's done.
• Cowork: Saker shows each step and waits for your OK.

Made for your phone:
• Home-screen widget: ask, speak or snap a photo in one tap
• Share a link, text, photo or file from any app to Saker
• Get a notification when a task is done
• Speak a task with your phone's voice typing
• Quick Settings tile and app shortcuts
• Alarms, timers, calendar events, calls and maps open in your phone's own apps, so you see the details first

One Saker account works here, on the web, on the desktop app and in Chrome, so your tasks follow you.

Saker asks before it sends an email, creates an event or does anything that can't be undone.

**Graphics:**
- App icon 512×512: `android/store/icon-512.png`
- Feature graphic 1024×500: `android/store/feature-graphic-1024x500.png`
- Phone screenshots: 4 to 8, portrait, taken on a phone (see below)

**Category:** Productivity · **Contact email:** the support address · **Website:** https://saker.llc

## App content

- **Privacy policy:** https://saker.llc/privacy
- **Ads:** No ads
- **App access:** "All or some functionality is restricted" → give review a test account (email and password) on work.saker.llc. Make a separate account for this; don't use your own.
- **Content rating:** questionnaire → Utility/Productivity; no violence, sexual content, gambling or drugs. Users can talk to an AI: answer "Yes" to user-generated content shared between users only if shared pages/receipts count; Saker's shared receipts are links people choose to share, so answer Yes and mention they can be turned off.
- **Target audience:** 18 and over (the privacy policy says Saker isn't for under-18s).
- **News app:** No. **Government app:** No. **Financial features:** None. **Health:** None.
- **AI-generated content:** Yes — Saker generates text, documents and images with AI. Reporting: tap thumbs down under any reply and choose "Harmful or offensive" (or another reason), with an optional note. Reports are logged for review.

## Data safety

Data is encrypted in transit: **Yes**. People can ask for their data to be deleted: **Yes** (Settings → Privacy and data → Delete account, or by email).

Collected (none are "shared" — AI model providers are service providers acting for Saker):

| Data type | Why | Optional? |
| --- | --- | --- |
| Personal info → Name, Email address | Account management | Required |
| Personal info → User IDs | Account management | Required |
| Messages → Other in-app messages (tasks and replies) | App functionality | Required |
| Photos and videos → Photos | App functionality (photos you attach to a task) | Optional |
| Files and docs | App functionality (files you attach) | Optional |
| Calendar → Calendar events | App functionality (only if you connect Google) | Optional |
| Messages → Emails | App functionality (only if you connect Google) | Optional |
| App activity → App interactions | Analytics, fraud prevention and security | Required |
| App info and performance → Crash logs, Diagnostics | App functionality (Sentry error reports) | Required |
| Device or other IDs | Fraud prevention and security (sign-in alerts) | Required |

Not collected: location, contacts, audio (voice tasks use the phone's own speech typing and Saker only receives the text), health, financial info, web history.

## Phone screenshots

On the phone: open work.saker.llc in Chrome, tap ⋮ → Add to Home screen (or install the test build), sign in to the demo account, then take screenshots of:
1. A finished research answer with sources
2. The new task screen with the Work / Cowork switch
3. A task waiting for your OK (approval card)
4. A slide deck or document Saker made

## Testing and release

1. Test and release → Testing → Closed testing → create track, add a Google Group or email list with **at least 12 testers**.
2. Upload the `.aab` from the "Saker for Android" workflow run (Artifacts → saker-android).
3. Testers must opt in from the link and keep the app for **14 days**.
4. Then apply for production access from the Dashboard.
5. Test and release → App integrity → copy the **App signing key SHA-256** into both
   `work/frontend/public/.well-known/assetlinks.json` and `code/apps/web/public/.well-known/assetlinks.json`
   (next to the upload key that's there now) and redeploy, or the app shows a browser bar.
