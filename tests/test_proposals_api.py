"""Tests for persistent reroute action proposals & human-in-the-loop approval ledger."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.api.main import create_app
from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.proposals import get_rw_engine_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model


@pytest.fixture(scope="module")
def proposal_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("proposals_env")
    db_url = f"sqlite:///{tmp_path / 'proposals_test.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=120)
    load_dataset_to_db(dataset, rw_engine)

    model_dir = tmp_path / "models"
    train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-proposals-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)

    app = create_app()
    app.dependency_overrides[get_rw_engine_dep] = lambda: rw_engine
    app.dependency_overrides[get_readonly_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor

    sample_shipment_id = str(dataset.shipments.iloc[0]["shipment_id"])
    return TestClient(app), sample_shipment_id


def test_create_list_and_approve_proposal(proposal_env) -> None:
    client, shipment_id = proposal_env

    # Empty ledger initially
    res_empty = client.get("/api/v1/proposals")
    assert res_empty.status_code == 200
    assert res_empty.json() == []

    # Create a persistent proposal backed by deterministic simulation
    res_create = client.post(
        "/api/v1/proposals",
        json={
            "shipment_id": shipment_id,
            "new_mode": "Air",
            "requested_by": "Ops Lead A",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["proposal_id"].startswith("PRP-")
    assert created["shipment_id"] == shipment_id
    assert created["target_mode"] == "Air"
    assert created["status"] == "pending"
    assert created["requested_by"] == "Ops Lead A"
    assert created["decided_by"] is None

    # List filtered by status=pending
    res_pending = client.get("/api/v1/proposals?status=pending")
    assert res_pending.status_code == 200
    assert len(res_pending.json()) == 1
    assert res_pending.json()[0]["proposal_id"] == created["proposal_id"]

    # Approve proposal
    res_approve = client.patch(
        f"/api/v1/proposals/{created['proposal_id']}",
        json={
            "status": "approved",
            "decided_by": "VP Supply Chain",
            "decision_note": "Approved to protect Tier-1 SLA.",
        },
    )
    assert res_approve.status_code == 200
    decided = res_approve.json()
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "VP Supply Chain"
    assert decided["decision_note"] == "Approved to protect Tier-1 SLA."
    assert decided["decided_at"] is not None

    # Cannot decide an already-approved proposal (409 Conflict)
    res_conflict = client.patch(
        f"/api/v1/proposals/{created['proposal_id']}",
        json={"status": "rejected", "decided_by": "Second Reviewer"},
    )
    assert res_conflict.status_code == 409

    # Filtering by status=approved returns it; pending is now empty
    assert len(client.get("/api/v1/proposals?status=approved").json()) == 1
    assert client.get("/api/v1/proposals?status=pending").json() == []


def test_create_proposal_validation_and_404(proposal_env) -> None:
    client, _ = proposal_env

    # Missing both new_mode and new_carrier_id -> 422
    res_bad = client.post("/api/v1/proposals", json={"shipment_id": "SHP-00001"})
    assert res_bad.status_code == 422

    # Unknown shipment -> 404
    res_missing = client.post(
        "/api/v1/proposals",
        json={"shipment_id": "SHP-99999", "new_mode": "Air"},
    )
    assert res_missing.status_code == 404

    # Unknown proposal decision -> 404
    res_patch_404 = client.patch(
        "/api/v1/proposals/PRP-DOESNOTEXIST",
        json={"status": "rejected", "decided_by": "Ops"},
    )
    assert res_patch_404.status_code == 404


def test_concurrent_proposal_decision_returns_409_and_rate_limit_enforced(
    proposal_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify optimistic concurrency (only 1 winner on concurrent PATCH) and 429 rate limiting."""
    from concurrent.futures import ThreadPoolExecutor

    from src.api import rate_limit

    client, shipment_id = proposal_env
    rate_limit.reset_write_rate_limiter()

    res_create = client.post(
        "/api/v1/proposals",
        json={"shipment_id": shipment_id, "new_mode": "Air", "requested_by": "Concurrency Test"},
    )
    assert res_create.status_code == 201
    proposal_id = res_create.json()["proposal_id"]

    def _submit_decision(reviewer: str) -> int:
        resp = client.patch(
            f"/api/v1/proposals/{proposal_id}",
            json={"status": "approved", "decided_by": reviewer},
        )
        return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(_submit_decision, ["Reviewer A", "Reviewer B"]))
    assert statuses == [200, 409]

    # Tight sliding-window limiter triggers 429 + Retry-After header
    tight_limiter = rate_limit.SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    monkeypatch.setattr(rate_limit, "get_write_rate_limiter", lambda: tight_limiter)

    headers = {"X-Forwarded-For": "203.0.113.42"}
    assert (
        client.post(
            "/api/v1/proposals",
            json={"shipment_id": shipment_id, "new_mode": "Air"},
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/proposals",
            json={"shipment_id": shipment_id, "new_mode": "Air"},
            headers=headers,
        ).status_code
        == 201
    )
    res_limited = client.post(
        "/api/v1/proposals",
        json={"shipment_id": shipment_id, "new_mode": "Air"},
        headers=headers,
    )
    assert res_limited.status_code == 429
    assert int(res_limited.headers["Retry-After"]) >= 1
