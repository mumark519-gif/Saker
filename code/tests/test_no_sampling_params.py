from pathlib import Path


def test_requests_never_set_temperature():
    """Current Claude and GPT models reject temperature/top_p/top_k with a 400, so no request may send them."""
    source = (Path(__file__).parents[1] / "apps/api/app/ai/adapters.py").read_text()
    for name in ('"temperature"', '"top_p"', '"top_k"'):
        assert name not in source
