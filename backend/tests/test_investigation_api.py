from datetime import UTC, datetime

from agents import EvidenceGroundedInvestigationAgent
from api.dependencies import InvestigationRuntime, get_investigation_runtime
from api.main import app
from orchestration import InvestigationGraph
from tools import ToolObservation, ToolQuery, ToolResultStatus


class BoundaryReadTools:
    def _result(self, tool_name: str, data: dict) -> ToolObservation:
        return ToolObservation(
            status=ToolResultStatus.SUCCESS,
            source="api-test-boundary",
            query=ToolQuery(tool_name=tool_name, parameters={"scope": "api-test"}),
            collected_at=datetime.now(UTC),
            data=data,
            raw_reference=f"test://{tool_name}",
        )

    async def get_service_health(self, service, environment):
        return self._result("get_service_health", {"state": "degraded"})

    async def get_logs(self, service, environment, start, end, query=None):
        return self._result("get_logs", {"entries": ["api boundary observation"]})

    async def get_metrics(self, service, environment, start, end, metric_names):
        return self._result("get_metrics", {"error_rate": 0.18})

    async def get_recent_deployments(self, service, environment, limit=10):
        return self._result("get_recent_deployments", {"deployments": []})

    async def check_health(self, service, environment):
        raise AssertionError("Not used by the investigation plan")


class BoundaryLLM:
    async def generate_structured(
        self, *, system_prompt, messages, response_model, metadata=None
    ):
        import json

        payload = json.loads(messages[0]["content"])
        ids = payload["allowed_evidence_ids"]
        return response_model.model_validate(
            {
                "summary": "The supplied boundary observations support one hypothesis.",
                "hypotheses": [
                    {
                        "statement": (
                            "The supplied degraded health and error metric are correlated."
                        ),
                        "confidence": 0.7,
                        "supporting_evidence_ids": ids[:2],
                        "contradicting_evidence_ids": [],
                    }
                ],
                "confidence": 0.7,
                "missing_evidence": [],
                "evidence_sufficient": True,
            }
        )


def test_api_executes_real_agent_graph_and_stores_result(client):
    agent = EvidenceGroundedInvestigationAgent(BoundaryReadTools(), BoundaryLLM())
    runtime = InvestigationRuntime(
        graph=InvestigationGraph(agent), available=True, unavailable_reasons=()
    )
    app.dependency_overrides[get_investigation_runtime] = lambda: runtime
    try:
        created = client.post(
            "/api/v1/incidents",
            json={
                "title": "API boundary incident",
                "service": "checkout",
                "environment": "staging",
                "severity": "high",
                "source": "api-test-boundary",
            },
        )
        incident_id = created.json()["id"]

        executed = client.post(
            "/api/v1/agents/run", json={"incident_id": incident_id}
        )
        assert executed.status_code == 200
        assert executed.json()["status"] == "completed"
        assert len(executed.json()["evidence"]) == 4

        retrieved = client.get(f"/api/v1/incidents/{incident_id}/investigation")
        assert retrieved.status_code == 200
        assert retrieved.json()["incident_id"] == incident_id
        assert retrieved.json()["hypotheses"][0]["supporting_evidence_ids"]
    finally:
        app.dependency_overrides.clear()
