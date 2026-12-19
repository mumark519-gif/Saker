# Microsoft Store listing (Saker for Windows)

Everything for Partner Center (partner.microsoft.com/dashboard) → Apps and games → **Saker AI**.

## Before the first submission

1. Partner Center developer account (individual, a one-time fee paid by you) and identity verification.
2. **Reserve the name** "Saker AI" → Product management → **Product identity**. Copy into the GitHub repository
   (Settings → Secrets and variables → Actions → **Variables**):
   - `MSSTORE_IDENTITY_NAME` = Package/Identity/Name
   - `MSSTORE_PUBLISHER` = Package/Identity/Publisher (starts with `CN=`)
   - `MSSTORE_PUBLISHER_NAME` = Package/Properties/PublisherDisplayName
3. Build: push a tag `windows-v1.2.0` (or Actions → *Saker for Windows (Microsoft Store)* → Run workflow) and download
   **saker-windows-msixbundle** from the run. The Store signs the package after certification: no certificate needed.

## Packages

Upload `Saker.msixbundle` (x64 and Arm64). Device families: Windows 10 Desktop and Windows 11 (minimum 10.0.17763).
`runFullTrust` is a restricted capability: explain it in **Submission options → Restricted capabilities**:

> Saker is a desktop app built with Tauri. It runs as a full-trust desktop process to open its own windows, the
> system tray, the Quick Entry shortcut, saker:// links and, when the person turns it on, start at sign-in.

## Store listing (English, United States)

**Product name:** Saker AI

**Description:**

Saker is an AI that finishes the work for you. Hand it a task and get it back done, with a proof receipt showing what
was checked.

Saker Work
• Research any topic across many sources and get a clear answer with numbered citations
• Draft emails, documents, slide decks and spreadsheets, ready to edit and share
• Use the web for you: Saker opens sites, fills in forms and compares options in its own browser, and asks before it
  sends, buys or publishes anything
• Saker Care keeps an eye on your websites every day: uptime, speed (Lighthouse), broken links, security and search
  basics, plus what competitors change, with ideas to improve and a weekly report
• Work mode finishes on its own; Cowork mode shows each step and waits for your OK

Saker Code
• Background agents that write, test and fix code in your projects
• A full IDE with terminal, Git, pull requests and a reviewer that checks every change
• Connect a folder on this PC and Saker works on your own files

Made for Windows
• Quick Entry: press a shortcut anywhere to ask Saker
• Lives in the system tray and can start when you sign in
• saker:// links open tasks straight in the app
• Notifications when a task is done

One Saker account works on Windows, the web, Android and in Chrome. Free to start; paid plans add more usage.

**What's new in this version (1.2):**
Research now searches several angles at once, reads scholarly papers and checks every key number in a second source.
Saker's browser is faster and can do much more on pages. Sign in with an emailed code. Saker Care adds Lighthouse
scores, Core Web Vitals and security checks.

**Product features (one per line, up to 20):**
- Hand off research, writing, files and web tasks and get them back done
- Answers with numbered citations from many sources
- Scholarly paper search for evidence-based research
- Documents, slide decks and spreadsheets you can edit and export
- Its own browser that fills forms and compares options
- Approval before anything is sent, bought or published
- Saker Care: daily checks of your websites with a weekly report
- Lighthouse scores and Core Web Vitals for your sites
- Competitor page watch with alerts
- AI coding agents with a full IDE, terminal and Git
- Works on your own folders on this PC
- Quick Entry shortcut from anywhere
- System tray and start at sign-in
- One account on Windows, web, Android and Chrome

**Search terms (up to 7):** AI assistant, AI agent, research, coding agent, productivity, automation, website monitor

**Screenshots (Desktop, 1920×1080 or 1366×768, PNG, 1-10):** take them in the app at full screen:
1. A finished research answer with citations
2. New task screen with Work / Cowork
3. Saker's browser filling a form, with the approval card
4. Saker Care with Lighthouse scores
5. Saker Code IDE with an agent working

**Store logos:** 1:1 300×300 and 2:3 (poster) 720×1080 are optional but recommended; the 1:1 box art can be made from
`icons/icon.png` on the dark `#262624` background.

**Category:** Productivity · Subcategory: none

**Privacy policy URL:** https://saker.llc/privacy · **Website:** https://saker.llc · **Support contact:** https://saker.llc/contact

**Copyright:** © 2026 Saker

## Properties

- **Age ratings:** complete the IARC questionnaire: category *All other app types*; the app lets people communicate
  with an AI and can show user-generated content only when people share a link themselves; no violence, sexual content,
  gambling, drugs or purchases of digital goods inside the app. Expected rating: 12+ / PEGI 12 because of unmoderated
  AI chat (answer honestly).
- **Pricing:** Free. Paid plans are bought on saker.llc (Paddle). The Microsoft Store allows non-game apps to use their
  own payments; don't add Store in-app products.
- **System requirements:** Internet connection; Windows 10 version 1809 or later; 4 GB RAM recommended.
- **Accessibility:** tick "This product has been tested to meet accessibility guidelines" only after checking keyboard
  use and Narrator yourself.

## After submission

Certification usually takes 1-3 business days. Each later release: push a new `windows-vX.Y.Z` tag, upload the new
bundle in a new submission and fill in *What's new*.
