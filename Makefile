.PHONY: backend-install backend-dev backend-test dashboard-install dashboard-dev dashboard-build

backend-install:
	cd backend && python -m pip install -e ".[dev]"

backend-dev:
	cd backend && uvicorn api.main:app --reload --port 8000

backend-test:
	cd backend && pytest

dashboard-install:
	cd dashboard && npm install

dashboard-dev:
	cd dashboard && npm run dev

dashboard-build:
	cd dashboard && npm run build
