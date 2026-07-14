.PHONY: test fixtures dev

test:
	cd backend && python -m pytest tests -q

fixtures:
	cd backend && python tests/make_fixtures.py

dev:
	cd backend && uvicorn app.main:app --reload --port 8000
