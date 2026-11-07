# Falcon Work V1 demo

This is a development demonstration of one verified coding Job. The local Docker-backed A/B/C acceptance scenarios and sandbox-boundary check passed on 2026-09-24. This does not establish production-grade hostile-code isolation or validate an external model on every host.

## Prerequisites

1. Run database migrations through Alembic head and start the Falcon API/frontend.
2. Start a trusted Docker daemon. Build the local test image: `docker build -t falcon-code-sandbox:py311 infra/code-sandbox`.
3. Configure `FALCON_CODE_EXECUTION_ENABLED=true` and leave `FALCON_CODE_EXECUTION_BACKEND=docker`. The `local_test` backend is only accepted with `APP_ENV=testing` and is not a deployment option.
4. Configure a coding-capable model. For a paid provider, set `FALCON_WORK_MODEL_COST_CEILINGS_JSON` with an operator-certified **upper-bound** input/output price for the exact `provider:model` route. Without that ceiling Falcon stops before calling the provider. Keep credentials outside the repository/archive. The default finite Job limits still apply.

## Success scenario

1. Create a Project in Falcon. In Code, import a UTF-8 repository ZIP containing a failing pytest suite; inspect and accept the import proposal. Do not import credential files.
2. In Work, choose that Project and **Verified coding job**. Enter: “Find why this repository is failing its tests, fix the problem, run the tests again, and prove that the repository now passes.”
3. Explicitly grant `read_repo`, `write_repo`, `run_tests`, and `run_command` for this Project, then start the Job.
4. Open the Job detail. It must show a failed baseline test, a persisted source change, a worker test, and a separate independent final test with exit code 0 and a passed pytest count. Open Proof of Work and inspect action IDs, test-output references, repair count, budget, and the modified-file evidence. Only that observed result permits `completed`.

## Interruption and unresolved failure

- The automated hard-restart acceptance test is `tests/test_work_kernel_v1.py::test_v1_hard_process_death_resumes_from_persisted_apply`. It kills a worker process after a real edit commit, reloads the Job from the database in a fresh session, resumes, and checks that the edit action was not duplicated.
- The unresolved-failure acceptance test is `tests/test_work_kernel_v1.py::test_v1_unsolved_case_stops_at_repair_limit_with_failure_proof`. The model proposes ineffective edits; Falcon performs only the configured two repair cycles, records the last failed test and stops `failed`.

Run the V1 logic and migration tests with `python -m pytest -q tests/test_work_kernel_v1.py tests/test_work_kernel_v1_migration.py` from an environment with the repository's test dependencies. Those use the explicit `local_test` backend. With Docker Desktop running and the image built, run `python -m pytest -q tests/test_work_v1_docker_runtime.py tests/test_work_v1_docker_acceptance.py` to check the actual local container boundary and all three acceptance scenarios. For the entire backend suite in a restricted Windows sandbox, use `python -m pytest -q -p no:cacheprovider --basetemp=.test-tmp/pytest-full-suite tests`. Production deployment still needs host-specific isolation/security validation before running arbitrary untrusted repositories.
