# ADR-0002: Celery rather than Arq for simulation jobs

- Status: accepted, not yet built (worker lands with the first background job in Phase 1)
- Date: 2026-12-09
- Spec: §2 (Redis plus Arq or Celery)

## Context
Monte Carlo PBPK runs (1,000+ solves by default, SPEC §9) are CPU-bound. They need process isolation, hard time limits, retries and monitoring.

## Decision
Celery with the prefork pool and Redis as the broker. Every task sets `time_limit` and `soft_time_limit`, because solver hangs were seen in testing (VALIDATION.md, numerical findings).

## Alternatives
Arq is asyncio-first. CPU-bound work would block its event loop unless a process pool was added on top, which rebuilds what Celery's prefork pool already does.

## Consequences
Heavier dependency, but mature. Flower is available for monitoring. Revisit if profiling shows JAX or Julia is needed (SPEC §2).
