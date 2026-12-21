"""Google Ads sign-up counting: one tag file shared by the marketing site and Saker Work, allowed by Work's
Content-Security-Policy, and named on the privacy and subprocessors pages."""
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE_TAG = REPO / "code/apps/web/src/lib/googleAds.ts"
WORK_TAG = REPO / "work/frontend/src/lib/googleAds.ts"


def test_marketing_site_and_work_share_one_tag_file():
    assert CODE_TAG.read_text(encoding="utf-8") == WORK_TAG.read_text(encoding="utf-8")


def test_tag_is_loaded_by_the_marketing_site_and_the_sign_in_screen():
    assert "loadGoogleAds()" in (REPO / "code/apps/web/src/main.tsx").read_text(encoding="utf-8")
    auth = (REPO / "work/frontend/src/components/AuthScreen.tsx").read_text(encoding="utf-8")
    assert "loadGoogleAds()" in auth
    # Password sign-up, the emailed code and Google or GitHub each count a new account.
    assert auth.count("trackSignUp()") == 3


def test_work_csp_allows_google_tag_only_from_google_hosts():
    config = (REPO / "work/infra/docker/nginx.frontend.conf.template").read_text(encoding="utf-8")
    csp = next(line for line in config.splitlines() if "Content-Security-Policy" in line and "add_header" in line)
    script_src = csp.split("script-src", 1)[1].split(";", 1)[0].split()
    assert script_src[0] == "'self'"
    assert all(host.startswith("https://") and "google" in host for host in script_src[1:])
    assert "https://www.googletagmanager.com" in script_src
    assert "'unsafe-inline'" not in script_src


def test_privacy_pages_name_google_ads():
    legal = (REPO / "code/apps/web/src/pages/marketing/LegalPages.tsx").read_text(encoding="utf-8")
    assert '{ name: "Google Ads"' in legal
    assert "<h2>Advertising and cookies</h2>" in legal
