import pytest

from app.core.contracts import ProviderResponse
from app.services.ai.providers import BaseProvider, ProviderError, ProviderRouter


class DownProvider(BaseProvider):
    name = "down"
    model = "slow"

    def __init__(self, retryable=True):
        self.calls = 0
        self.retryable = retryable

    def available(self):
        return True

    def generate(self, prompt, **kwargs):
        self.calls += 1
        raise ProviderError("timed out", provider=self.name, retryable=self.retryable)

    def stream(self, prompt, **kwargs):
        self.calls += 1
        raise ProviderError("timed out", provider=self.name, retryable=self.retryable)
        yield ""  # pragma: no cover


class UpProvider(BaseProvider):
    name = "up"
    model = "good"

    def __init__(self):
        self.models = []

    def available(self):
        return True

    def generate(self, prompt, **kwargs):
        self.models.append(kwargs.get("model"))
        return ProviderResponse(self.name, self.model, "ok", None)

    def stream(self, prompt, **kwargs):
        self.models.append(kwargs.get("model"))
        yield "ok"


def _router(down, up=None):
    router = ProviderRouter()
    router.providers = {"down": down, "up": up or UpProvider()}
    return router


def test_down_provider_is_skipped_while_cooling():
    down = DownProvider()
    router = _router(down)
    for _ in range(5):
        assert router.generate("hi", provider="down").provider == "up"
    assert down.calls == 1


def test_stream_skips_cooling_provider():
    down = DownProvider()
    router = _router(down)
    assert "".join(router.stream("hi", provider="down")) == "ok"
    assert "".join(router.stream("hi", provider="down")) == "ok"
    assert down.calls == 1


def test_stream_still_fails_cleanly_when_every_provider_is_down():
    router = ProviderRouter()
    router.providers = {"down": DownProvider()}
    for _ in range(2):
        with pytest.raises(ProviderError):
            "".join(router.stream("hi", provider="down"))


def test_cooling_provider_is_tried_again_after_cooldown():
    down = DownProvider()
    router = _router(down)
    router.generate("hi", provider="down")
    router._cooling_until["down"] = 0.0
    router.generate("hi", provider="down")
    assert down.calls == 2


def test_cooling_provider_still_answers_when_it_is_the_only_one():
    down = DownProvider()
    router = ProviderRouter()
    router.providers = {"down": down}
    for _ in range(2):
        with pytest.raises(ProviderError):
            router.generate("hi", provider="down")
    assert down.calls == 2


def test_a_non_retryable_error_does_not_start_a_cooldown():
    down = DownProvider(retryable=False)
    router = _router(down)
    router.generate("hi", provider="down")
    router.generate("hi", provider="down")
    assert down.calls == 2


def test_the_chosen_model_only_goes_to_the_chosen_provider():
    up = UpProvider()
    router = _router(DownProvider(), up)
    router.generate("hi", provider="down", model="slow-large")
    router.generate("hi", provider="down", model="slow-large")
    assert up.models == [None, None]


def test_budgeted_call_still_uses_only_its_provider():
    down = DownProvider()
    router = _router(down)
    router.generate("hi", provider="up")
    with pytest.raises(ProviderError):
        router.generate("hi", provider="down", allow_fallback=False)
    assert down.calls == 1
