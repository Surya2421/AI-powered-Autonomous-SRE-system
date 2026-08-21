import pytest
from pydantic import ValidationError

from models import Incident, Severity


def test_incident_requires_real_service_name():
    with pytest.raises(ValidationError):
        Incident(
            title="Alert",
            service="",
            environment="production",
            severity=Severity.HIGH,
            source="monitor",
        )
