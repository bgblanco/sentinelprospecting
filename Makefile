
SHELL := /bin/bash

.PHONY: dev demo stop clean logs shell

dev:
	@echo "Starting Sentinel Prospecting..."
	@mkdir -p data/uploads data/exports data/lidar
	docker compose up --build

demo:
	@echo "Seeding demo data..."
	docker compose exec api python /app/scripts/seed_demo.py

stop:
	@echo "Stopping services..."
	docker compose down

clean:
	@echo "Cleaning up..."
	docker compose down -v
	rm -rf data/uploads/* data/exports/* data/lidar/*

logs:
	docker compose logs -f

shell:
	docker compose exec api /bin/bash
