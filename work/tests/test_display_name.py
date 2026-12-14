from app.services.oauth_service import _first_name


def test_first_name_from_google_and_github_profiles():
    assert _first_name({"given_name": "Muhammad", "name": "Muhammad Umar"}) == "Muhammad"
    assert _first_name({"name": "Ada Lovelace"}) == "Ada"
    assert _first_name({"login": "octocat"}) == ""
