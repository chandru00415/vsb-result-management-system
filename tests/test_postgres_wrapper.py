"""
Unit tests for PostgreSQL adapter helpers in db.py.
"""

from db import DBIntegrityError, PG_SCHEMA_SQL, _is_postgres_target, _translate_sql_to_postgres


def test_postgres_target_detection_and_placeholder_translation():
    assert _is_postgres_target("postgresql://user:pass@host/db") is True
    assert _is_postgres_target("postgres://user:pass@host/db") is True
    assert _is_postgres_target("/tmp/vsb_results.db") is False
    assert _is_postgres_target(None) is False

    sql = "SELECT * FROM users WHERE username = ? AND role = ?"
    assert _translate_sql_to_postgres(sql) == "SELECT * FROM users WHERE username = %s AND role = %s"
    assert len(DBIntegrityError) >= 1
    assert "CREATE TABLE IF NOT EXISTS marks" in PG_SCHEMA_SQL
    assert "BYTEA" in PG_SCHEMA_SQL
