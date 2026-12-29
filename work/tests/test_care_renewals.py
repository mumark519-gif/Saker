"""Saker Care warns before a site's domain registration or HTTPS certificate runs out, and says when it's renewed."""
from __future__ import annotations

import io
import json
from datetime import timedelta

from test_guardians import PAGES, site  # noqa: F401 - the local test site fixture
from test_saker_care import _setup

from app.database import SessionLocal
from app.models import Notification
from app.services import care, guardian_checks


def _rdap(expires: str | None, registrar: str | None = "Namecheap, Inc.") -> dict:
    data: dict = {"objectClassName": "domain", "events": [{"eventAction": "registration", "eventDate": "2019-01-01T00:00:00Z"}]}
    if expires:
        data["events"].append({"eventAction": "expiration", "eventDate": expires})
    if registrar:
        data["entities"] = [{"roles": ["registrar"], "vcardArray": ["vcard", [["version", {}, "text", "4.0"],
                                                                               ["fn", {}, "text", registrar]]]}]
    return data


class FakeResponse:
    def __init__(self, status: int, body: bytes = b""):
        self.status_code, self._body = status, io.BytesIO(body)

    def iter_content(self, size):
        while chunk := self._body.read(size):
            yield chunk

    def close(self):
        pass


def _registry(records: dict[str, dict | None], asked: list[str]):
    def get(url, timeout=15, method="GET"):
        domain = url.rsplit("/", 1)[1]
        asked.append(domain)
        record = records.get(domain)
        return (FakeResponse(404) if record is None else FakeResponse(200, json.dumps(record).encode())), url, 5.0
    return get


def test_the_registered_domain_and_its_expiry_are_found_from_rdap():
    asked: list[str] = []
    when = (care._now() + timedelta(days=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
    get = _registry({"rise.co.uk": _rdap(when)}, asked)
    info = guardian_checks.domain_expiry("https://www.shop.rise.co.uk/menu", get=get)
    assert asked == ["shop.rise.co.uk", "rise.co.uk"]  # longest name first; stops at the registered one
    assert info["domain"] == "rise.co.uk" and info["registrar"] == "Namecheap, Inc." and info["days"] in (11, 12)

    # Registries that don't publish an end date, unknown names, IP addresses: no guess, no alert.
    assert guardian_checks.domain_expiry("https://rise.de/", get=_registry({"rise.de": _rdap(None)}, [])) is None
    assert guardian_checks.domain_expiry("https://nowhere.example/", get=_registry({}, [])) is None
    assert guardian_checks.domain_expiry("http://203.0.113.9/", get=_registry({}, [])) is None
    assert guardian_checks.certificate_expiry("http://plain.example/") is None


def test_heads_ups_come_before_the_domain_lapses_each_step_once_and_renewal_closes_the_loop(client, site, monkeypatch):  # noqa: F811
    headers, project = _setup(client)
    made = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Rise Bakery"},
                                      {"url": "https://rival.example/", "label": "Rival", "role": "competitor"}]})
    assert made.status_code == 201, made.text
    state = {"domain_days": 45, "cert_days": 70}
    looked: list[str] = []

    def domain(url, **kw):
        looked.append(url)
        return {"domain": "risebakery.pk", "expires": (care._now() + timedelta(days=state["domain_days"])).isoformat(),
                "registrar": "PKNIC", "days": state["domain_days"]}

    monkeypatch.setattr(guardian_checks, "domain_expiry", domain)
    monkeypatch.setattr(guardian_checks, "certificate_expiry",
                        lambda url: {"host": "risebakery.pk", "days": state["cert_days"]})
    alerts = lambda db: [n.title for n in db.query(Notification).filter(Notification.kind == "care_alert")  # noqa: E731
                         .order_by(Notification.created_at).all()]

    with SessionLocal() as db:
        now = care._now()
        assert care.renewals_due(db, now) == 1 and len(looked) == 1  # competitors aren't looked after
        assert alerts(db) == []  # 45 days out: nothing to say yet
        assert care.renewals_due(db, now + timedelta(hours=2)) == 0  # once a day

        state["domain_days"] = 29
        day = now + timedelta(days=1)
        care.renewals_due(db, day)
        assert alerts(db) == ["risebakery.pk expires in 29 days"]
        note = db.query(Notification).filter(Notification.title == "risebakery.pk expires in 29 days").one()
        assert "Renew it at PKNIC and turn on auto-renew" in note.message
        assert "Rise Bakery and any email on risebakery.pk stop working" in note.message

        state["domain_days"] = 20  # same step (30): not told again
        care.renewals_due(db, day + timedelta(days=1))
        assert len(alerts(db)) == 1

        state.update(domain_days=6, cert_days=9)  # closer: the 7-day step, and a certificate that stopped renewing
        care.renewals_due(db, day + timedelta(days=2))
        assert alerts(db)[1:] == ["risebakery.pk expires in 6 days", "risebakery.pk's security certificate expires in 9 days"]
        cert = db.query(Notification).filter(Notification.title.like("%certificate%")).one()
        assert "automatic renewal seems to have stopped" in cert.message

        state.update(domain_days=-2)
        care.renewals_due(db, day + timedelta(days=3))
        assert alerts(db)[-1] == "risebakery.pk has expired" and "grace period" in db.query(Notification).filter(
            Notification.title == "risebakery.pk has expired").one().message

        state.update(domain_days=363, cert_days=89)  # renewed both
        care.renewals_due(db, day + timedelta(days=4))
        assert alerts(db)[-2:] == ["risebakery.pk is renewed", "risebakery.pk's certificate is renewed"]
        care.renewals_due(db, day + timedelta(days=5))
        assert alerts(db)[-1] == "risebakery.pk's certificate is renewed"  # nothing more

    # The Care page shows the dates under the site, counting down between looks.
    view = client.get("/work/care/overview", headers=headers).json()
    renewals = view["guardians"][0]["uptime"][0]["renewals"]
    assert renewals["domain"]["name"] == "risebakery.pk" and renewals["domain"]["registrar"] == "PKNIC"
    assert renewals["domain"]["warn"] is False and renewals["certificate"]["warn"] is False
    assert renewals["domain"]["days"] <= 363


def test_a_lookup_that_fails_never_stops_the_other_checks(client, site, monkeypatch):  # noqa: F811
    headers, project = _setup(client)
    client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]})
    monkeypatch.setattr(guardian_checks, "domain_expiry", lambda url, **kw: (_ for _ in ()).throw(RuntimeError("rdap down")))
    monkeypatch.setattr(care, "uptime_due", lambda db, now: 0)
    started: list = []
    monkeypatch.setattr(care, "start_run", lambda db, plan: started.append(plan) or None)
    with SessionLocal() as db:
        care.run_due(db)  # no exception escapes; the daily checks and research still run
    view = client.get("/work/care/overview", headers=headers).json()
    assert view["guardians"][0]["uptime"][0]["renewals"] is None


def test_days_left_are_counted_down_between_looks():
    now = care._now()
    asset = {"renewals": {"checked_at": (now - timedelta(days=3)).isoformat(),
                          "domain": {"domain": "a.com", "days": 33, "expires": None, "registrar": None},
                          "certificate_days": 16}}
    out = care._renewals_out(asset, now)
    assert out["domain"]["days"] == 30 and out["domain"]["warn"] is True
    assert out["certificate"]["days"] == 13 and out["certificate"]["warn"] is True
    assert care._renewals_out({}, now) is None
    assert care._warn_level(31, care.DOMAIN_WARN_DAYS) is None and care._warn_level(7, care.DOMAIN_WARN_DAYS) == 7
