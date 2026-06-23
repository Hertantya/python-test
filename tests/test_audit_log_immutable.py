import gc
import shutil
import sqlite3
import tempfile
from pathlib import Path

from src.audit.audit_log import AuditLog


def _fresh_db() -> tuple[Path, str]:
    tmp_dir = tempfile.mkdtemp()
    return Path(tmp_dir) / "audit.db", tmp_dir


def _cleanup(tmp_dir: str) -> None:
    # Force any lingering connection objects to be garbage-collected (closing
    # their underlying file handles) before we try to delete the folder.
    gc.collect()
    # ignore_errors=True: on Windows a handle may release a moment late; a
    # failed cleanup of a temp folder must not fail the test itself.
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_update_is_blocked():
    db_path, tmp_dir = _fresh_db()
    try:
        log = AuditLog(db_path)
        log.log_event("test_event", "unit test", {"x": 1}, retention_years=1)

        con = sqlite3.connect(db_path)
        try:
            con.execute("UPDATE audit_log SET event_type='hacked' WHERE id=1")
            con.commit()
            raise AssertionError("UPDATE should have been blocked but succeeded")
        except sqlite3.DatabaseError as e:
            assert "append-only" in str(e)
        finally:
            con.close()
    finally:
        _cleanup(tmp_dir)
    print("PASS: UPDATE is blocked by DB trigger")


def test_delete_is_blocked():
    db_path, tmp_dir = _fresh_db()
    try:
        log = AuditLog(db_path)
        log.log_event("test_event", "unit test", {"x": 1}, retention_years=1)

        con = sqlite3.connect(db_path)
        try:
            con.execute("DELETE FROM audit_log WHERE id=1")
            con.commit()
            raise AssertionError("DELETE should have been blocked but succeeded")
        except sqlite3.DatabaseError as e:
            assert "append-only" in str(e)
        finally:
            con.close()
    finally:
        _cleanup(tmp_dir)
    print("PASS: DELETE is blocked by DB trigger")


def test_no_mutation_methods_exist():
    assert not hasattr(AuditLog, "update_event")
    assert not hasattr(AuditLog, "delete_event")
    print("PASS: AuditLog class exposes no update/delete methods at all")


if __name__ == "__main__":
    test_update_is_blocked()
    test_delete_is_blocked()
    test_no_mutation_methods_exist()