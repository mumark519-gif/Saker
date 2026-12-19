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

## Like Claude's Android app

- **Home-screen widget** (`SakerWidget`, `res/layout/widget_saker.xml`): "Ask Saker" starts a new task, the
  microphone speaks one, the camera opens a new task with a one-tap "Take or choose a photo" (`#/?attach=photo`,
  handled in `work/frontend/src/lib/arrival.ts` and `Composer.tsx`; a web page can't open the camera by itself).
- **Speak a task** (`VoiceActivity`): the phone's own speech recognizer; Saker opens with the words in the message box.
  No microphone permission: Saker only receives the text.
- **Share → Saker** (`ShareActivity`): a link or text shared from any app becomes a new task.
- **Share photos and files → Saker**: images, PDFs, Word files, CSV, audio and video shared from any app go to the
  launcher's share target (`share_target` in `values.xml`). Chrome posts them to the site's service worker
  (`work/frontend/public/sw.js`, `/share-target`), which keeps them for the message box and opens a new task.
- **Splash and icon**: a dark splash with Saker's mark while the app opens (needs the `FileProvider`), and an adaptive
  icon with a monochrome layer for Android 13 themed icons.
- **Offline**: the site's service worker shows `offline.html` instead of the browser's error page.
- **Notifications**: web push from the site, delegated to the app. While a task runs, the site offers once to turn
  them on (`NotifyNudge.tsx`).
- **Launcher shortcuts** (long-press the icon, `res/xml/shortcuts.xml`): New task, Speak a task, Saker Code.
- **Quick Settings tile** (`SakerTileService`): pull down, tap "Ask Saker", speak.
- All of them open the app with `Launch.java` (`https://work.saker.llc/?app=android#/?q=…`).
