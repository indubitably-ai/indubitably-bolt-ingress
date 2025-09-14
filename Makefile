.PHONY: up down logs test test-unit test-int reset

up:
	cd infra && docker compose up -d --build

down:
	cd infra && docker compose down -v

logs:
	cd infra && docker compose logs -f --tail=200

test: test-unit test-int

test-unit:
	pytest -q tests/unit

test-int:
	pytest -q tests/integration

reset: down up
