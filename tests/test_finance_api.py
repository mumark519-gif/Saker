from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from billing_support import paid_auth as _paid_auth
from pydantic import ValidationError

from app.api.finance import FinanceAssumptions
from app.finance.artifacts import _run_artifact_metadata, create_finance_artifacts, discard_finance_artifacts
from app.finance.data import (
    AssetType,
    CommoditySeries,
    ExchangeRate,
    FinanceDataRateLimitError,
    InMemoryFinanceDataProvider,
    MarketQuote,
    SourceCitation,
    TimeSeriesPoint,
)
from app.models import AgentTask
from app.services.artifact_storage import store_generated_artifacts, user_artifact_root


def _legacy_finance_fixture(username, inputs, *, execute=True):
    """Seed retained pre-migration history, never exercise new admission via a bypass."""
    from app.database import SessionLocal
    from app.finance.workflow import FINANCE_WORKFLOW
    from app.services.task_service import enqueue, run_task

    with SessionLocal() as db:
        task = enqueue(db, username, "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW, **inputs})
        if execute:
            run_task(db, task)
        return task.id


def test_finance_api_validates_analyst_fcff_component_contract():
    valid = {
        "ebit": 1000, "tax_rate": 0.25, "depreciation_and_amortization": 120,
        "capital_expenditures": 200, "change_in_net_working_capital": 30,
        "currency": "USD", "period_end": "2026-01-31", "source_reference": "FY filing adjustment worksheet",
    }
    assumptions = FinanceAssumptions(fcff_components=valid)
    assert assumptions.model_dump(exclude_none=True)["fcff_components"]["ebit"] == 1000
    with pytest.raises(ValidationError):
        FinanceAssumptions(fcff_components={**valid, "tax_rate": 1.25})
    with pytest.raises(ValidationError):
        FinanceAssumptions(fcff_components={**valid, "invented_metric": 1})
    with pytest.raises(ValidationError):
        FinanceAssumptions(fcff_components={**valid, "period_end": "2026-02-30"})
    with pytest.raises(ValidationError):
        FinanceAssumptions(fcff_components={**valid, "source_reference": "   "})
    with pytest.raises(ValidationError):
        FinanceAssumptions(base_free_cash_flow=640, fcff_components=valid)


def test_conflicting_fcff_inputs_are_rejected_before_finance_run_is_queued(client, db_session):
    _, headers = _auth(client)
    before = db_session.query(AgentTask).count()
    response = client.post("/api/v1/finance/runs", headers=headers, json={
        "primary_symbol": "NVDA",
        "assumptions": {
            "base_free_cash_flow": 640,
            "fcff_components": {
                "ebit": 1000, "tax_rate": 0.25, "depreciation_and_amortization": 120,
                "capital_expenditures": 200, "change_in_net_working_capital": 30,
                "currency": "USD", "period_end": "2026-01-31", "source_reference": "FY filing",
            },
        },
    })
    assert response.status_code == 422
    assert db_session.query(AgentTask).count() == before


@pytest.mark.parametrize("hint,expected", [(None, "300"), (120, "300"), (86_400, "86400"), (999_999, "86400")])
def test_market_api_rate_limit_header_matches_safe_provider_retry_hint(client, monkeypatch, hint, expected):
    import app.api.finance as finance_api

    class LimitedProvider:
        def get_quote(self, *_args, **_kwargs):
            raise FinanceDataRateLimitError(
                "Provider quota reached.", provider="alpha_vantage", retry_after_seconds=hint,
            )

    monkeypatch.setattr(finance_api, "create_finance_data_provider", LimitedProvider)
    _, headers = _auth(client)
    response = client.get("/api/v1/finance/market/quote?symbol=NVDA", headers=headers)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == expected
    assert response.json()["detail"]["code"] == "finance_data_rate_limited"


def _auth(client):
    suffix = uuid4().hex[:8]
    username = f"finance-api-{suffix}"
    password = "testpassword"
    response = client.post(
        "/register",
        json={"username": username, "password": password, "email": f"{suffix}@example.com"},
    )
    assert response.status_code in {200, 201}
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    return username, {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_finance_run_is_durable_reports_progress_and_is_user_scoped(client, monkeypatch):
    from billing_support import paid_auth
    from test_finance_workflow import _provider

    from app.database import SessionLocal
    from app.finance import data
    from app.services.work_core import process_next_work_run

    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    created = client.post(
        "/api/v1/finance/runs",
        headers=headers,
        json={
            "primary_symbol": "nvda",
            "comparison_symbols": ["amd"],
            "goal": "Value NVIDIA and compare AMD.",
            "assumptions": {
                "discount_rate": 0.1,
                "terminal_growth_rate": 0.03,
                "forecast_growth_rates": [0.1, 0.09, 0.08, 0.07, 0.06],
            },
            "artifacts": {"spreadsheet": False, "memo": False},
        },
    )
    assert created.status_code == 200
    run_id = created.json()["id"]
    assert created.json()["status"] == "queued" and created.json()["work_job_id"] == run_id
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        assert process_next_work_run(worker).status == "completed"

    detail = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers)
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["status"] == "completed"
    assert payload["output"]["primary_symbol"] == "NVDA"
    assert payload["output"]["comparison_symbols"] == ["AMD"]
    assert payload["proof_available"]
    assert any(event["type"] == "FINANCE_PROGRESS" for event in payload["events"])

    listing = client.get("/api/v1/finance/runs", headers=headers)
    assert listing.status_code == 200
    assert run_id in {item["id"] for item in listing.json()}

    _, other_headers = _auth(client)
    assert client.get(f"/api/v1/finance/runs/{run_id}", headers=other_headers).status_code == 404


def test_finance_run_rejects_foreign_project(client):
    _, headers = _auth(client)
    response = client.post(
        "/api/v1/finance/runs",
        headers=headers,
        json={"primary_symbol": "NVDA", "project_id": "not-owned"},
    )
    assert response.status_code == 404


def test_completed_finance_run_can_be_revised_with_owned_lineage(client, monkeypatch, db_session):
    from billing_support import paid_auth
    from test_finance_workflow import _provider

    from app.database import SessionLocal
    from app.finance import data
    from app.models import WorkJob
    from app.services.work_core import process_next_work_run

    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    original = client.post("/api/v1/finance/runs", headers=headers, json={"primary_symbol": "NVDA"}).json()
    original_id = original["id"]
    with SessionLocal() as worker:
        assert process_next_work_run(worker).status == "completed"
    body = {"primary_symbol": "NVDA", "revision_of": original_id,
            "assumptions": {"discount_rate": 0.12, "net_debt": -200}}
    revised = client.post("/api/v1/finance/runs", headers=headers, json=body)
    assert revised.status_code == 200, revised.text
    revised_id = revised.json()["id"]
    assert revised_id != original_id
    assert revised.json()["revision_of"] == original_id
    with SessionLocal() as worker:
        assert process_next_work_run(worker).status == "completed"
    revised_detail = client.get(f"/api/v1/finance/runs/{revised_id}", headers=headers).json()
    assert revised_detail["status"] == "completed"
    assert revised_detail["output"]["assumptions"]["discount_rate"] == 0.12
    assert db_session.get(WorkJob, revised_id).plan_json["revision_of"] == original_id
    assert db_session.query(AgentTask).count() == 0
    original_after = client.get(f"/api/v1/finance/runs/{original_id}", headers=headers).json()
    assert any(event["type"] == "revision_created" and event["payload"]["revision_run_id"] == revised_id
               for event in original_after["events"])
    _, other_headers = _auth(client)
    assert client.post("/api/v1/finance/runs", headers=other_headers, json=body).status_code == 404
    assert client.post("/api/v1/finance/runs", headers=headers,
                       json={**body, "primary_symbol": "AMD"}).status_code == 422


def test_legacy_failed_finance_retry_migrates_and_preserves_owner_scope(client, monkeypatch):
    from billing_support import paid_auth
    from test_finance_workflow import _provider

    import app.services.task_service as task_service
    from app.database import SessionLocal
    from app.finance import data
    from app.services.work_core import process_next_work_run

    attempts = []

    def flaky_workflow(inputs, *, username, run_id, progress):
        attempts.append((run_id, dict(inputs)))
        if len(attempts) == 1:
            raise RuntimeError("provider secret must not appear in the task error")
        progress("valuation", "Calculated valuation.", 80, None)
        return {"status": "completed", "run_id": run_id, "primary_symbol": inputs["primary_symbol"], "artifacts": []}

    monkeypatch.setattr(task_service, "run_company_analysis", flaky_workflow)
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    username, headers = paid_auth(client)
    original_id = _legacy_finance_fixture(username, {"primary_symbol": "NVDA"})
    original = client.get(f"/api/v1/finance/runs/{original_id}", headers=headers).json()
    assert original["status"] == "failed"
    assert "provider secret" not in original["error"]

    _, other_headers = _auth(client)
    assert client.post(f"/api/v1/finance/runs/{original_id}/retry", headers=other_headers).status_code == 404
    retried = client.post(f"/api/v1/finance/runs/{original_id}/retry", headers=headers)
    assert retried.status_code == 200
    retry_id = retried.json()["id"]
    assert retry_id != original_id
    assert retried.json()["retry_of"] == original_id
    assert attempts[0][1]["primary_symbol"] == "NVDA"
    with SessionLocal() as worker:
        assert process_next_work_run(worker).status == "completed"
    assert client.get(f"/api/v1/finance/runs/{retry_id}", headers=headers).json()["status"] == "completed"
    original_after = client.get(f"/api/v1/finance/runs/{original_id}", headers=headers).json()
    assert original_after["status"] == "failed"
    assert any(event["type"] == "retry_created" for event in original_after["events"])
    duplicate_retry = client.post(f"/api/v1/finance/runs/{original_id}/retry", headers=headers)
    assert duplicate_retry.status_code == 200
    assert duplicate_retry.json()["id"] == retry_id
    assert len(attempts) == 1
    assert client.post(f"/api/v1/finance/runs/{retry_id}/retry", headers=headers).status_code == 409


def test_legacy_finance_numeric_overflow_history_retains_safe_error(client, monkeypatch):
    import app.services.task_service as task_service
    from app.finance.valuation import discounted_cash_flow

    def overflowing_workflow(inputs, *, username, run_id, progress):
        progress("valuation", "Calculating DCF.", 58, None)
        discounted_cash_flow(
            base_free_cash_flow=inputs["assumptions"]["base_free_cash_flow"],
            growth_rates=[1.0], discount_rate=0.1, terminal_growth_rate=0.03,
        )

    monkeypatch.setattr(task_service, "run_company_analysis", overflowing_workflow)
    username, headers = _paid_auth(client)
    run_id = _legacy_finance_fixture(username, {"primary_symbol": "NVDA", "assumptions": {"base_free_cash_flow": 1e308}})
    detail = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()
    assert detail["status"] == "failed"
    assert detail["output"] is None
    assert detail["error"] == (
        "Finance valuation exceeded the supported numeric range. Review cash-flow and rate assumptions, then retry."
    )
    assert any(item["type"] == "progress" for item in detail["events"])
    assert detail["events"][-1]["type"] == "failed"


def test_legacy_stalled_finance_run_migrates_once_after_progress_timeout(client, db_session, monkeypatch):
    from billing_support import paid_auth

    from app.api import finance as finance_api
    from app.models import WorkJob

    monkeypatch.setattr(
        finance_api, "settings", replace(finance_api.settings, inline_task_execution=False),
    )
    username, headers = paid_auth(client)
    run_id = _legacy_finance_fixture(username, {"primary_symbol": "NVDA"}, execute=False)
    original = db_session.get(AgentTask, run_id)
    original.status = "running"
    original.started_at = datetime.now(timezone.utc) - timedelta(hours=2)
    original.updated_at = datetime.now(timezone.utc)
    db_session.commit()
    assert client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()["stalled"] is False
    assert client.post(f"/api/v1/finance/runs/{run_id}/retry", headers=headers).status_code == 409

    original.updated_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db_session.commit()
    detail = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["stalled"] is True
    _, other_headers = _auth(client)
    assert client.post(f"/api/v1/finance/runs/{run_id}/retry", headers=other_headers).status_code == 404

    retry = client.post(f"/api/v1/finance/runs/{run_id}/retry", headers=headers)
    assert retry.status_code == 200
    retry_id = retry.json()["id"]
    assert retry.json()["status"] == "queued"
    assert retry.json()["retry_of"] == run_id
    after = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()
    assert after["status"] == "failed"
    assert after["stalled"] is False
    assert [item["type"] for item in after["events"]].count("stalled") == 1
    assert [item["type"] for item in after["events"]].count("retry_created") == 1
    repeat = client.post(f"/api/v1/finance/runs/{run_id}/retry", headers=headers)
    assert repeat.status_code == 200
    assert repeat.json()["id"] == retry_id
    assert db_session.query(AgentTask).filter(AgentTask.username == username).count() == 1
    assert db_session.query(WorkJob).filter(WorkJob.username == username).count() == 1


def test_legacy_finance_run_artifact_reopens_for_owner_only(client, monkeypatch):
    import app.services.task_service as task_service

    def workflow_with_artifact(inputs, *, username, run_id, progress):
        path = user_artifact_root(username) / f"{run_id}-finance-evidence.json"
        path.write_text('{"source":"test provider"}', encoding="utf-8")
        return {
            "status": "completed",
            "run_id": run_id,
            "primary_symbol": inputs["primary_symbol"],
            "artifacts": [_run_artifact_metadata(path, run_id)],
        }

    monkeypatch.setattr(task_service, "run_company_analysis", workflow_with_artifact)
    owner, headers = _paid_auth(client)
    run_id = _legacy_finance_fixture(owner, {"primary_symbol": "NVDA"})
    reopened = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()
    artifact = reopened["output"]["artifacts"][0]
    assert artifact["name"].startswith(run_id)
    downloaded = client.get(artifact["download"], headers=headers)
    assert downloaded.content == b'{"source":"test provider"}'
    assert downloaded.headers["x-artifact-sha256"] == artifact["sha256"]

    _, other_headers = _auth(client)
    assert client.get(artifact["download"], headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/finance/runs/{run_id}", headers=other_headers).status_code == 404
    assert client.get(artifact["download"].replace(run_id, uuid4().hex, 1), headers=headers).status_code == 404
    (user_artifact_root(owner) / artifact["name"]).write_text('{"source":"changed"}', encoding="utf-8")
    assert client.get(artifact["download"], headers=headers).status_code == 409


def test_legacy_finance_run_artifact_downloads_from_shared_s3_storage(client, monkeypatch):
    import boto3

    import app.services.artifact_storage as storage_module
    import app.services.task_service as task_service

    objects = {}
    local_files = []

    class FakeS3:
        def upload_file(self, filename, bucket, key, ExtraArgs):
            assert bucket == "falcon-test-bucket"
            assert ExtraArgs["ServerSideEncryption"] == "AES256"
            objects[key] = Path(filename).read_bytes()

        def download_file(self, bucket, key, filename):
            assert bucket == "falcon-test-bucket"
            Path(filename).write_bytes(objects[key])

    monkeypatch.setattr(boto3, "client", lambda service, region_name: FakeS3())
    monkeypatch.setattr(
        storage_module, "settings",
        replace(storage_module.settings, file_storage_backend="s3", s3_bucket="falcon-test-bucket"),
    )

    def workflow_with_artifact(inputs, *, username, run_id, progress):
        path = user_artifact_root(username) / f"{run_id}-finance-evidence.json"
        path.write_text('{"source":"shared storage"}', encoding="utf-8")
        local_files.append(path)
        metadata = _run_artifact_metadata(path, run_id)
        metadata["storage_key"] = store_generated_artifacts([path], username)[path.name]
        return {"status": "completed", "run_id": run_id, "primary_symbol": inputs["primary_symbol"],
                "artifacts": [metadata]}

    monkeypatch.setattr(task_service, "run_company_analysis", workflow_with_artifact)
    username, headers = _paid_auth(client)
    run_id = _legacy_finance_fixture(username, {"primary_symbol": "NVDA"})
    artifact = client.get(f"/api/v1/finance/runs/{run_id}", headers=headers).json()["output"]["artifacts"][0]
    assert artifact["storage_key"] in objects
    local_files[0].unlink()
    assert client.get(artifact["download"], headers=headers).content == b'{"source":"shared storage"}'
    objects[artifact["storage_key"]] = b"changed"
    assert client.get(artifact["download"], headers=headers).status_code == 409


def test_finance_generated_s3_batch_cleans_local_copies_and_rolls_back_failed_upload(tmp_path, monkeypatch):
    import boto3

    import app.services.artifact_storage as storage_module

    objects = {}

    class FakeS3:
        uploads = 0
        fail_on = None

        def upload_file(self, filename, bucket, key, ExtraArgs):
            self.uploads += 1
            if self.uploads == self.fail_on:
                raise RuntimeError("injected S3 failure")
            objects[key] = Path(filename).read_bytes()

        def delete_object(self, Bucket, Key):
            objects.pop(Key, None)

    fake = FakeS3()
    monkeypatch.setattr(boto3, "client", lambda service, region_name: fake)
    monkeypatch.setattr(
        storage_module, "settings",
        replace(storage_module.settings, file_storage_backend="s3", s3_bucket="falcon-test-bucket"),
    )
    result = {"primary_symbol": "NVDA", "assumptions": {}, "company": {}, "analysis": {}, "sources": []}
    success_dir = tmp_path / "success"
    artifacts = create_finance_artifacts(
        output_directory=success_dir, username="finance-owner", run_id="success-run", result=result,
    )
    assert len(artifacts) == 2
    assert all(item["storage_key"] in objects for item in artifacts)
    assert not any(success_dir.iterdir())
    repeated = create_finance_artifacts(
        output_directory=success_dir, username="finance-owner", run_id="success-run", result=result,
    )
    assert {item["storage_key"] for item in artifacts}.isdisjoint(
        {item["storage_key"] for item in repeated}
    )
    assert not any(success_dir.iterdir())
    successful_keys = set(objects)

    with pytest.raises(ValueError, match="does not belong"):
        discard_finance_artifacts(
            output_directory=success_dir, username="other-owner", run_id="success-run",
            artifacts=[{**artifacts[0], "storage_key": "generated/not-owned/key/" + artifacts[0]["name"]}],
        )
    assert set(objects) == successful_keys
    discard_finance_artifacts(
        output_directory=success_dir, username="finance-owner", run_id="success-run",
        artifacts=artifacts,
    )
    assert set(objects) == successful_keys - {item["storage_key"] for item in artifacts}
    successful_keys = set(objects)

    fake.fail_on = fake.uploads + 2
    failed_dir = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="injected S3 failure"):
        create_finance_artifacts(
            output_directory=failed_dir, username="finance-owner", run_id="failed-run", result=result,
        )
    assert set(objects) == successful_keys
    assert not any(failed_dir.iterdir())


def test_finance_history_is_not_displaced_by_unrelated_tasks(client, db_session):
    username, headers = _auth(client)
    now = datetime.now(timezone.utc)
    finance_id = uuid4().hex
    records = [
        AgentTask(
            id=finance_id,
            username=username,
            goal="Analyze a company",
            status="completed",
            input_json={"workflow": "finance.company_analysis"},
            created_at=now - timedelta(days=1),
        )
    ]
    records.extend(
        AgentTask(
            id=uuid4().hex,
            username=username,
            goal="Unrelated task",
            status="completed",
            input_json={"workflow": "research.deep"},
            created_at=now + timedelta(seconds=index),
        )
        for index in range(301)
    )
    db_session.add_all(records)
    db_session.commit()

    response = client.get("/api/v1/finance/runs", headers=headers)
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [finance_id]


def test_finance_history_can_page_to_older_runs(client, db_session):
    username, headers = _auth(client)
    now = datetime.now(timezone.utc)
    records = [
        AgentTask(
            id=uuid4().hex,
            username=username,
            goal=f"Finance run {index}",
            status="completed",
            input_json={"workflow": "finance.company_analysis"},
            created_at=now + timedelta(seconds=index),
        )
        for index in range(105)
    ]
    db_session.add_all(records)
    db_session.commit()

    first = client.get("/api/v1/finance/runs", headers=headers)
    second = client.get("/api/v1/finance/runs?offset=100", headers=headers)
    assert first.status_code == second.status_code == 200
    assert len(first.json()) == 100
    assert len(second.json()) == 5
    assert not ({item["id"] for item in first.json()} & {item["id"] for item in second.json()})


def test_market_quote_endpoint_uses_normalized_provider_contract(client, monkeypatch):
    citation = SourceCitation(
        citation_id="quote-1",
        provider="memory",
        dataset="GLOBAL_QUOTE",
        title="Quote fixture",
        url="memory://quote/NVDA",
        retrieved_at="2026-09-04T00:00:00Z",
        as_of="2026-09-03",
        parameters={"symbol": "NVDA"},
    )
    quote = MarketQuote(
        symbol="NVDA",
        asset_type=AssetType.STOCK,
        price=173.5,
        currency="USD",
        open=None,
        high=None,
        low=None,
        previous_close=None,
        change=None,
        change_percent=None,
        volume=None,
        market_time="2026-09-03",
        price_type="fixture",
        citations=(citation,),
    )
    provider = InMemoryFinanceDataProvider(quotes={(AssetType.STOCK, "NVDA"): quote})
    monkeypatch.setattr("app.api.finance.create_finance_data_provider", lambda: provider)
    _, headers = _auth(client)

    response = client.get(
        "/api/v1/finance/market/quote?symbol=nvda&asset_type=stock", headers=headers
    )

    assert response.status_code == 200
    assert response.json()["price"] == 173.5
    assert response.json()["citations"][0]["citation_id"] == "quote-1"


def test_market_endpoints_cover_etf_fx_crypto_and_commodity_with_sources(client, monkeypatch):
    citation = SourceCitation(
        citation_id="market-fixture", provider="memory", dataset="MARKET",
        title="Market fixture", url="memory://market", retrieved_at="2026-09-24T00:00:00Z",
        as_of="2026-09-23", parameters={},
    )
    etf = MarketQuote(
        symbol="SPY", asset_type=AssetType.ETF, price=600.0, currency="USD",
        open=None, high=None, low=None, previous_close=None, change=None,
        change_percent=None, volume=None, market_time="2026-09-23",
        price_type="fixture", citations=(citation,),
    )
    fx = ExchangeRate(
        base_currency="EUR", quote_currency="USD", asset_type=AssetType.FX,
        rate=1.1, bid=None, ask=None, refreshed_at="2026-09-23T12:00:00Z",
        timezone="UTC", citations=(citation,),
    )
    crypto = replace(fx, base_currency="BTC", asset_type=AssetType.CRYPTO, rate=65000.0)
    gold = CommoditySeries(
        symbol="GOLD", name="Gold", interval="monthly", unit="USD/oz",
        points=(TimeSeriesPoint("2026-08-01", 2400.0), TimeSeriesPoint("2026-09-01", 2500.0)),
        warnings=(), citations=(citation,),
    )
    provider = InMemoryFinanceDataProvider(
        quotes={(AssetType.ETF, "SPY"): etf}, fx_rates={("EUR", "USD"): fx},
        crypto_rates={("BTC", "USD"): crypto},
        commodity_series={("GOLD", "monthly"): gold},
    )
    monkeypatch.setattr("app.api.finance.create_finance_data_provider", lambda: provider)
    _, headers = _auth(client)
    cases = (
        ("/api/v1/finance/market/quote?symbol=spy&asset_type=etf", "price", 600.0),
        ("/api/v1/finance/market/fx?base=EUR&quote=USD", "rate", 1.1),
        ("/api/v1/finance/market/crypto?symbol=BTC&quote=USD", "rate", 65000.0),
    )
    for path, field, expected in cases:
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.json()[field] == expected
        assert response.json()["citations"][0]["citation_id"] == "market-fixture"
    commodity = client.get("/api/v1/finance/market/commodities/GOLD?interval=monthly&limit=24", headers=headers)
    assert commodity.status_code == 200
    assert commodity.json()["points"][-1] == {"date": "2026-09-01", "value": 2500.0}
    assert commodity.json()["citations"][0]["citation_id"] == "market-fixture"
    assert client.get("/api/v1/finance/market/fx?base=EUR&quote=USD").status_code == 401


def test_finance_endpoints_require_authentication(client):
    assert client.get("/api/v1/finance/runs").status_code == 401
    assert client.get("/api/v1/finance/market/quote?symbol=NVDA").status_code == 401
