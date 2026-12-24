# Saker's logo next to its emails in Gmail

Gmail shows a brand's logo in the inbox (like eBay or Airbnb) instead of a letter in a circle in one of two ways.
Saker's emails already carry the logo **inside** the message; these steps are for the round picture in the inbox list.

Files, served from the marketing site:

| File | Use |
| --- | --- |
| `https://saker.llc/brand/saker-email-avatar.png` | 1024×1024 square, safe for Gmail's round crop. Upload it as a profile picture (step 1). |
| `https://saker.llc/brand/saker-bimi.svg` | The same logo as SVG Tiny PS, the format BIMI requires (step 2). |

## 1. Now, free: a Google account for each address Saker sends from

Gmail can show the profile picture of the Google account that owns the sending address. This isn't guaranteed: it
depends on the account and on who receives the email. It's free, so try it first. An address on your own domain can
have a Google account without Gmail.

Do this for every address that sends mail: `support@saker.llc`, and the address in `SMTP_FROM` on Railway (the one
sign-up, sign-in and notification emails come from), if it's different.

1. Open accounts.google.com/signup in a private window. First name: **Saker**, last name empty.
2. On the address step choose **Use your existing email** and enter the address (for example `support@saker.llc`).
3. Google emails a code to that address: enter it (it arrives in Zoho Mail).
4. When the account is ready: profile picture → **Add profile picture** → upload `saker-email-avatar.png` →
   set who can see it to **Anyone**.

It can take up to a day to appear. Set up SPF and DKIM too (step 2, part 1); they help mail reach the inbox either way.

## 2. Later, the standard way: BIMI (all mailboxes, every address on the domain)

BIMI lets Gmail, Yahoo and others show the logo for **every** address `@saker.llc`, with no accounts.

DNS records at the domain registrar:

1. SPF and DKIM for each sender (Zoho Mail, and Resend or the SMTP service in `SMTP_FROM`) must pass and match
   `saker.llc`. Zoho and Resend each show the exact records in their dashboards.
2. DMARC, enforced (start with `quarantine`; check the reports for a week before `reject`):

   ```
   _dmarc.saker.llc  TXT  "v=DMARC1; p=quarantine; pct=100; rua=mailto:dmarc@saker.llc"
   ```
3. BIMI:

   ```
   default._bimi.saker.llc  TXT  "v=BIMI1; l=https://saker.llc/brand/saker-bimi.svg; a=https://saker.llc/brand/saker-vmc.pem"
   ```

What each mailbox needs:

- **Yahoo, AOL, Fastmail** and several others show the logo with just DMARC + the BIMI record (`a=` can be left
  empty: `a=;`) once the domain sends enough well-authenticated mail.
- **Gmail** also needs a mark certificate (the `a=` file), renewed about once a year:
  - a **VMC** needs the Saker logo as a **registered trademark** (it also adds Gmail's blue check), or
  - a **CMC** needs the logo shown publicly on saker.llc for **at least 12 months** first (no trademark needed).

  Until one of these is possible, step 1 is the only option for Gmail.
- **Apple Mail** has its own rules. Check Apple's current requirements before buying a certificate for it.

## Check

- After step 1: send a test from the address to a Gmail account; if Gmail uses the picture, it
  replaces the letter within a day.
- After step 2: use a BIMI checker (for example bimigroup.org's) on `saker.llc`; it should find the record, accept
  the SVG and, once you have one, the certificate.
