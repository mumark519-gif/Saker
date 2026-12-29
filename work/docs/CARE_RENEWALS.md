# Saker Care: domain and certificate renewals

A lapsed domain takes a site **and its email** down, and once the grace period ends someone else can register
the name. An expired HTTPS certificate makes browsers block the site. Both are trivial to fix a week ahead and
painful after, so Saker Care watches them for every site it looks after (not competitors).

- **Once a day** per site (`care.renewals_due`, run by `run_due` after the uptime pings): the domain's expiry
  date and registrar from RDAP (`guardian_checks.domain_expiry`, via rdap.org, every hop through the same
  public-address check), and the certificate's days left (`guardian_checks.certificate_expiry`). No AI, no usage.
  Sites on the same domain share one lookup per pass.
- **Heads-ups**: domain at 30, 14, 7, 3, 1 days and on expiry; certificate at 14, 7, 3, 1 days and on expiry
  (certificates normally renew themselves ~30 days ahead, so under 14 means renewal stopped). Each step is sent
  once, as a Care alert (in-app + email), saying when, where to renew (the registrar by name when the registry
  publishes it) and what breaks if it lapses. When it's renewed, one "renewed, nothing more to do" closes the loop.
- **Care page**: under each site, "acme.shop registered until Jul 28, 2027 · Certificate good for 61 days";
  a close one turns into a red "acme.shop expires in 6 days: renew it at Namecheap and turn on auto-renew". The
  at-a-glance card adds "· 1 renewal due". Days count down between looks.
- Registries that don't publish an end date (some country domains), IP addresses and plain-http sites get no
  guess and no alert. A failed lookup never stops the daily checks.

Tests: `tests/test_care_renewals.py`, `tests/e2e/test_care_renewals.py`, `frontend/tests/careRenewals.test.mjs`.
