import pytest

from app.core.contracts import ProviderResponse
from app.services.ai.providers import BaseProvider, ProviderError, ProviderRouter


class FailingProvider(BaseProvider):
    name = "failing"
    model = "bad"

    def available(self):
        return True

    def generate(self, prompt, **kwargs):
        raise ProviderError("quota exhausted", provider=self.name)


class WorkingProvider(BaseProvider):
    name = "working"
    model = "good"

    def available(self):
        return True

    def generate(self, prompt, **kwargs):
        return ProviderResponse(self.name, self.model, "ok", None)


def test_provider_router_fails_over():
    router = ProviderRouter()
    router.providers = {"failing": FailingProvider(), "working": WorkingProvider()}
    result = router.generate("hello", provider="failing")
    assert result.provider == "working"
    assert result.text == "ok"


def test_budgeted_provider_call_never_fails_over_to_unpriced_provider():
    router = ProviderRouter()
    router.providers = {"failing": FailingProvider(), "working": WorkingProvider()}
    with pytest.raises(ProviderError):
        router.generate("hello", provider="failing", allow_fallback=False)


class TemplateProvider(BaseProvider):
    name = "falcon"
    model = "falcon-core"

    def available(self):
        return True

    def generate(self, prompt, **kwargs):
        return ProviderResponse(self.name, self.model, "template-fallback", None)


def test_cloud_failover_does_not_silently_use_falcon_template():
    router = ProviderRouter()
    openai = FailingProvider()
    openai.name = "openai"
    router.providers = {
        "openai": openai,
        "falcon": TemplateProvider(),
        "working": WorkingProvider(),
    }
    result = router.generate("hello", provider="openai")
    assert result.provider == "working"
    assert result.text == "ok"


def test_cloud_outage_errors_instead_of_falcon_template():
    router = ProviderRouter()
    openai = FailingProvider()
    openai.name = "openai"
    router.providers = {"openai": openai, "falcon": TemplateProvider()}
    with pytest.raises(ProviderError, match="All configured AI providers failed"):
        router.generate("hello", provider="openai")


def test_explicit_falcon_preference_still_uses_template():
    router = ProviderRouter()
    router.providers = {"falcon": TemplateProvider(), "openai": FailingProvider()}
    result = router.generate("hello", provider="falcon")
    assert result.provider == "falcon"
    assert result.text == "template-fallback"
