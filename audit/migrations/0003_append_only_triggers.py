"""Database-level protection: audit rows can be inserted but never updated or deleted.

The model already refuses save()/delete() on existing rows, but QuerySet.update(),
QuerySet.delete() and direct SQL bypass model methods. These triggers make the
database itself reject such changes (SQLite and MySQL). PostgreSQL is not used by
this project; add an equivalent trigger if that ever changes.
"""
from django.db import migrations

TABLE = "audit_auditevent"
MESSAGE = "Audit events are append-only and cannot be changed or deleted."

SQLITE = [
    f"CREATE TRIGGER audit_no_update BEFORE UPDATE ON {TABLE} BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;",
    f"CREATE TRIGGER audit_no_delete BEFORE DELETE ON {TABLE} BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;",
]
MYSQL = [
    f"CREATE TRIGGER audit_no_update BEFORE UPDATE ON {TABLE} FOR EACH ROW "
    f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{MESSAGE}'",
    f"CREATE TRIGGER audit_no_delete BEFORE DELETE ON {TABLE} FOR EACH ROW "
    f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{MESSAGE}'",
]
DROP = ["DROP TRIGGER IF EXISTS audit_no_update", "DROP TRIGGER IF EXISTS audit_no_delete"]


def create_triggers(apps, schema_editor):
    statements = {"sqlite": SQLITE, "mysql": MYSQL}.get(schema_editor.connection.vendor, [])
    for sql in statements:
        schema_editor.execute(sql)


def drop_triggers(apps, schema_editor):
    if schema_editor.connection.vendor in ("sqlite", "mysql"):
        for sql in DROP:
            schema_editor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [("audit", "0002_actor_protect")]
    operations = [migrations.RunPython(create_triggers, drop_triggers)]
