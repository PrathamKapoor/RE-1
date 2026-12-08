"""A persistent local queue for human-supervised agent handoffs."""

import argparse
from contextlib import closing
import json
import sqlite3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    add.add_argument("id")
    add.add_argument("agent")
    add.add_argument("objective")
    add.add_argument("--after", action="append", default=[])
    record = commands.add_parser("record")
    record.add_argument("id")
    record.add_argument("agent")
    record.add_argument("result", type=json.loads)
    commands.add_parser("ready")
    commands.add_parser("status")
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.database)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS task (
                    id TEXT PRIMARY KEY NOT NULL,
                    agent TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    result TEXT,
                    recorded_at TEXT
                );
                CREATE TABLE IF NOT EXISTS dependency (
                    task_id TEXT REFERENCES task(id),
                    prerequisite TEXT REFERENCES task(id),
                    PRIMARY KEY (task_id, prerequisite),
                    CHECK (task_id != prerequisite)
                );
            """)
            unresolved = """
                SELECT 1 FROM dependency AS d
                JOIN task AS prerequisite ON prerequisite.id = d.prerequisite
                WHERE d.task_id = task.id AND prerequisite.result IS NULL
            """
            if args.command == "add":
                db.execute("INSERT INTO task (id, agent, objective) VALUES (?, ?, ?)",
                           (args.id, args.agent, args.objective))
                db.executemany("INSERT INTO dependency VALUES (?, ?)",
                               [(args.id, prerequisite) for prerequisite in args.after])
            elif args.command == "record":
                if not isinstance(args.result, dict):
                    parser.error("result must be a JSON object")
                changed = db.execute(f"""
                    UPDATE task SET result = ?, recorded_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND agent = ? AND result IS NULL
                      AND NOT EXISTS ({unresolved})
                """, (json.dumps(args.result), args.id, args.agent)).rowcount
                if changed != 1:
                    parser.error("task must exist, be ready, and match the assigned agent")
            elif args.command == "ready":
                rows = db.execute(f"""
                    SELECT id FROM task WHERE result IS NULL
                    AND NOT EXISTS ({unresolved}) ORDER BY rowid
                """)
                print(json.dumps([row["id"] for row in rows]))
            else:
                rows = [dict(row) for row in db.execute("SELECT * FROM task ORDER BY rowid")]
                for row in rows:
                    if row["result"] is not None:
                        row["result"] = json.loads(row["result"])
                    row["after"] = [
                        item["prerequisite"] for item in db.execute(
                            "SELECT prerequisite FROM dependency WHERE task_id = ? "
                            "ORDER BY prerequisite", (row["id"],)
                        )
                    ]
                print(json.dumps(rows, indent=2))
    except sqlite3.IntegrityError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
