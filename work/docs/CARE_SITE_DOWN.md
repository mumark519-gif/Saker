# Saker Care: when a site goes down

Saker Care looks at every site a Guardian looks after (not competitors) with a plain request: no AI, no usage.

- **Every hour while it's up.** A failed look is checked again 4 minutes later before anyone is told, so a single
  blip or a restart never wakes the owner.
- **Confirmed down:** one notification (important, reaches the phone, and by email) that says how long it has been
  down, why in plain words, and what to do. While down, Saker looks every 10 minutes, so "it's back" arrives quickly.
- **Still down after a day:** one reminder, not one an hour.
- **Back up:** one notification with how long it was down.

The Care page shows the same reason and next step under the site while it's down.

| Cause | When |
| --- | --- |
| Address doesn't resolve | DNS lookup fails (domain expired or records changed) |
| Certificate expired / not valid | HTTPS fails; the certificate's end date tells the two apart |
| Too slow to answer | No answer within 12 seconds |
| Connection refused | Hosting stopped or server off |
| App behind the host not running | 502, 503, 504 and the 52x codes |
| Site's own code failing | Other 5xx |
| Page not there any more | 404, 410 |
| Redirect loop | More than 5 redirects |

A 401 or 403 (often a bot wall) is not counted as down. Code: `app/services/care.py` (`uptime_due`, `_ping`,
`_CAUSES`); tests: `tests/test_guardians.py`, `tests/e2e/test_care_site_down.py`.

## Fix it with Saker

Under a down site, **Fix it with Saker** starts a task that already knows the site, why it's down, for how long and
where to look first for that cause (DNS and registration, the certificate, hosting dashboard and start-up logs, the
latest change, the redirect chain). It reads logs and settings through the person's connected hosting, domain or code
apps (or the browser with their own sign-in), and says exactly what it will do and waits for their OK before anything
that changes the live site or account (restart, redeploy, roll back, DNS, renew, pay). When done it opens the site
again and says what was wrong, what it did and how to stop it happening again.

- The task opens right away so the person can follow it and answer its questions.
- One fix at a time per site: a second tap opens the running task.
- While it runs, the site shows "Saker is fixing it" with a link. If it ends and the site is still down, the card
  says so, links to what it found and offers **Try again**.
- The down alert mentions the button; the "back up" alert says "after Saker's fix" when it was Saker's task.
- Usage limits apply like any task (the plain "resets at…" message).

API: `POST /work/care/guardians/{id}/fix {url}` → `{job_id, started}`; the overview's uptime entries carry
`fix: {job_id, state: working|done|failed|stopped, started_at}`. Code: `care.fix_down`, `care.fix_goal`,
`care._FIRST_LOOK`; tests: `tests/test_care_fix_down.py`, `tests/e2e/test_care_site_down.py`.
