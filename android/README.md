# Saker for Android (Google Play)

A Trusted Web Activity: Saker's own site (work.saker.llc, with code.saker.llc one tap away) full screen,
with no browser bar, as a Play Store app. Package name `llc.saker.app`.

- Built by `.github/workflows/android.yml` into a signed `.aab` (Android App Bundle).
- Verified by `/.well-known/assetlinks.json` on both sites (`work/frontend/public` and `code/apps/web/public`).
  After the first upload, Play Console → Test and release → App integrity shows the **app signing key** SHA-256.
  Add it to both files next to the upload key's, or the app shows a browser bar.
- **No buying in the app.** Google Play requires its own billing for anything bought in an app, so with
  `?app=android` the sites hide plans, prices and checkout (`src/lib/storeApp.ts`). People with a plan sign in and use it.

## Publishing (first time)

1. Play Console (play.google.com/console), one-time $25: create the app "Saker", free, app (not game).
2. A new personal account must run a **closed test with at least 12 testers for 14 days** before production.
3. Upload the `.aab` from the workflow run (Artifacts → saker-android) to the closed testing track.
4. Fill in the store listing (icon `store/icon-512.png`, a 1024×500 feature graphic, 2+ phone screenshots), the
   privacy policy URL (https://saker.llc/privacy), Data safety, content rating, and target audience.
5. Copy the app signing key SHA-256 into both assetlinks.json files and redeploy the sites.


## Phone actions

When Saker sets an alarm, starts a timer, adds a calendar event, calls a number or opens a map, the task shows a card. In this app, tapping it opens a `saker-phone://` link. `PhoneActionActivity` hands that link to the phone's own Clock, Calendar, Phone or Maps app, which shows the details before anything is saved. Its only extra permission is `SET_ALARM`, and it reads nothing from the phone. In a browser, events download as `.ics` files, calls open `tel:` links, and maps open Google Maps.
