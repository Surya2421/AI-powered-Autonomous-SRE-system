def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_incidents_start_empty(client):
    response = client.get("/api/v1/incidents")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}


def test_create_and_read_real_submitted_incident(client):
    payload = {
        "title": "Checkout latency alert",
        "service": "checkout",
        "environment": "staging",
        "severity": "high",
        "source": "integration-test",
    }
    created = client.post("/api/v1/incidents", json=payload)
    assert created.status_code == 201
    incident_id = created.json()["id"]

    fetched = client.get(f"/api/v1/incidents/{incident_id}")
    assert fetched.status_code == 200
    assert fetched.json()["title"] == payload["title"]


def test_unavailable_investigation_dependencies_never_fake_output(client):
    created = client.post(
        "/api/v1/incidents",
        json={
            "title": "Real submitted alert",
            "service": "api",
            "environment": "staging",
            "severity": "medium",
            "source": "integration-test",
        },
    )
    response = client.post(
        "/api/v1/agents/run", json={"incident_id": created.json()["id"]}
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["message"] == "Investigation dependencies are unavailable."
    assert "observability" in " ".join(detail["reasons"])


def test_missing_investigation_returns_explicit_not_run_response(client):
    created = client.post(
        "/api/v1/incidents",
        json={
            "title": "Submitted alert",
            "service": "api",
            "environment": "staging",
            "severity": "medium",
            "source": "integration-test",
        },
    )
    response = client.get(
        f"/api/v1/incidents/{created.json()['id']}/investigation"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "No investigation has been run."


def test_dashboard_overview_is_derived_from_repository(client):
    response = client.get("/api/v1/dashboard/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["active_incidents"] == 0
    assert body["pending_approvals"] == 0
