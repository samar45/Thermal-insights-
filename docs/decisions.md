# Decisions

- 2026-07-14: docs/architecture.md was missing from the repo; reconstructed it from CLAUDE.md rather than blocking Phase 1.
- 2026-07-14: Docker not installed on the dev machine; docker-compose.yml written per spec but phase acceptance verified with local venv + uvicorn/pytest.
- 2026-07-14: Pair inputs: ingest attaches `stack_b`/`profile_b` to the primary profile so change.py keeps the standard analyze(stack, profile) signature.
- 2026-07-14: Analysis is synchronous inside POST /analyze (small POC inputs); GET /results/{id} re-serves stored results.
- 2026-07-14: Real test imagery: Sentinel-2 L2A COGs from the AWS public bucket (sentinel-cogs.s3.us-west-2.amazonaws.com, Copernicus open licence), windowed-read into <20 MB crops via tests/fetch_real_fixtures.py; unit tests use only synthetic fixtures.
