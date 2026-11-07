from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_work_kernel_v1_migration_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'work-kernel-v1.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "0018_work_kernel_v1")
        assert "work_execution_actions" in inspect(engine).get_table_names()
        columns = {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        assert {"kind", "permissions_json", "budget_json", "consumed_json", "criterion_json",
                "repair_cycles", "proof_json"} <= columns
        command.downgrade(config, "0017_social_login")
        assert "work_execution_actions" not in inspect(engine).get_table_names()
        assert "proof_json" not in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        command.upgrade(config, "head")
        assert "work_execution_actions" in inspect(engine).get_table_names()
        assert {"title", "runner_token", "runner_generation", "runner_lease_expires_at", "pause_requested"} <= {
            column["name"] for column in inspect(engine).get_columns("work_jobs")
        }
        command.downgrade(config, "0035_encrypt_work_form_fields")
        assert "pause_requested" not in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        command.upgrade(config, "head")
        command.downgrade(config, "0020_work_job_title")
        assert "runner_token" not in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        command.upgrade(config, "head")
        command.downgrade(config, "0019_social_identity_link")
        assert "title" not in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        command.upgrade(config, "head")
        assert {"title", "runner_token"} <= {column["name"] for column in inspect(engine).get_columns("work_jobs")}
    finally:
        engine.dispose()
