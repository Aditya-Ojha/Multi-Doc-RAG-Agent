import json
import logging
import os
import subprocess
import sys

from app.core.logging import JsonFormatter


def test_json_formatter_preserves_fields_and_exception():
    try:
        raise ValueError("bad input")
    except ValueError:
        record = logging.LogRecord(
            "app.test",
            logging.ERROR,
            __file__,
            1,
            "Failed: %s",
            ("item",),
            sys.exc_info(),
        )
    record.document_id = 42
    event = json.loads(JsonFormatter().format(record))

    assert event["timestamp"].endswith("+00:00")
    assert event["level"] == "ERROR"
    assert event["logger"] == "app.test"
    assert event["message"] == "Failed: item"
    assert event["fields"] == {"document_id": 42}
    assert "ValueError: bad input" in event["exception"]


def test_cli_logging_and_level():
    env = {**os.environ, "LOG_LEVEL": "INFO"}
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "Multi-Doc RAG CLI\n"
    assert json.loads(result.stderr)["message"] == "CLI started"

    env["LOG_LEVEL"] = "warning"
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr == ""


def test_invalid_log_level_fails():
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        env={**os.environ, "LOG_LEVEL": "invalid"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Invalid LOG_LEVEL" in result.stderr


def test_migration_logs_are_json_and_sql_stays_on_stdout():
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        env={
            **os.environ,
            "DATABASE_URL": "postgresql+psycopg://user:password@localhost/test",
            "LOG_LEVEL": "INFO",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert "CREATE TABLE" in result.stdout
    events = [json.loads(line) for line in result.stderr.splitlines()]
    assert any(event["logger"].startswith("alembic.") for event in events)
