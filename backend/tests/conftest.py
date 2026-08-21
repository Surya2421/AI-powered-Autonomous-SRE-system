import pytest
from fastapi.testclient import TestClient

from api.dependencies import (
    approval_repository,
    code_context_repository,
    code_index,
    diagnosis_repository,
    execution_repository,
    incident_repository,
    investigation_repository,
    policy_gate_repository,
    recovery_plan_repository,
    resolution_repository,
    verification_repository,
)
from api.main import app


@pytest.fixture(autouse=True)
def clear_repository() -> None:
    approval_repository._items.clear()
    approval_repository._by_incident.clear()
    incident_repository._items.clear()
    investigation_repository._items.clear()
    code_context_repository._items.clear()
    diagnosis_repository._items.clear()
    execution_repository._items.clear()
    execution_repository._by_idempotency.clear()
    execution_repository._by_incident.clear()
    resolution_repository._items.clear()
    verification_repository._items.clear()
    policy_gate_repository._items.clear()
    recovery_plan_repository._items.clear()
    code_index._snapshots.clear()
    code_index._active_repository_id = None


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
