import pytest

from app.agents.github_client import GitHubAPIError, GitHubClient, GitHubValidationError


class Response:
    def __init__(self, status_code, *, location="", chunks=()):
        self.status_code = status_code
        self.headers = {"Location": location} if location else {}
        self.chunks = chunks
        self.closed = False

    def iter_content(self, chunk_size):
        yield from self.chunks

    def close(self):
        self.closed = True


def test_archive_redirect_uses_fresh_credential_free_request(monkeypatch):
    api_response = Response(302, location="https://codeload.github.com/falcon/repo/legacy.zip/main")
    archive_response = Response(200, chunks=[b"ab", b"cd"])
    client = GitHubClient(token="private-token", api_url="https://api.github.com")
    called = {}
    monkeypatch.setattr(client.session, "get", lambda url, **kwargs: api_response)

    def download(url, **kwargs):
        called.update({"url": url, **kwargs})
        return archive_response

    monkeypatch.setattr("app.agents.github_client.requests.get", download)
    assert client.download_repository_archive("falcon/repo", "main", 4) == b"abcd"
    assert called["url"].startswith("https://codeload.github.com/")
    assert "headers" not in called and "token" not in str(called)
    assert called["allow_redirects"] is False
    assert api_response.closed and archive_response.closed


@pytest.mark.parametrize("location", [
    "http://codeload.github.com/falcon/repo.zip",
    "https://attacker.invalid/steal",
    "https://codeload.github.com.evil.invalid/archive",
    "https://user:pass@codeload.github.com/archive",
])
def test_archive_rejects_untrusted_redirect(monkeypatch, location):
    client = GitHubClient(token="private-token")
    response = Response(302, location=location)
    monkeypatch.setattr(client.session, "get", lambda url, **kwargs: response)
    monkeypatch.setattr("app.agents.github_client.requests.get", lambda *args, **kwargs: pytest.fail("redirect followed"))
    with pytest.raises(GitHubAPIError):
        client.download_repository_archive("falcon/repo", "main", 10)
    assert response.closed


def test_archive_download_stops_at_size_limit(monkeypatch):
    client = GitHubClient(token="private-token")
    response = Response(200, chunks=[b"abc", b"def"])
    monkeypatch.setattr(client.session, "get", lambda url, **kwargs: response)
    with pytest.raises(GitHubValidationError):
        client.download_repository_archive("falcon/repo", "main", 5)
    assert response.closed
