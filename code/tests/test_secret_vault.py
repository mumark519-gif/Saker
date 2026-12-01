from app.security import decrypt_secret, encrypt_secret


def test_fernet_roundtrip(monkeypatch):
    monkeypatch.setenv("APP_SECRET_KEY", "unit-test-secret-key-please-change")
    from app.config import get_settings

    get_settings.cache_clear()
    token = encrypt_secret("github_pat_example")
    assert token.startswith("fernet:")
    assert decrypt_secret(token) == "github_pat_example"
    get_settings.cache_clear()


def test_legacy_xor_still_decrypts(monkeypatch):
    monkeypatch.setenv("APP_SECRET_KEY", "unit-test-secret-key-please-change")
    from app.config import get_settings
    from app import security as sec

    get_settings.cache_clear()
    legacy = sec._legacy_xor_encrypt("legacy-token")
    assert not legacy.startswith("fernet:")
    assert decrypt_secret(legacy) == "legacy-token"
    get_settings.cache_clear()
