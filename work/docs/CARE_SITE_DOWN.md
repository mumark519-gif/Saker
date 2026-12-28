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
