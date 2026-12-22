import sqlite3
import sqlite_vec
import sys


def main(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    conn.enable_load_extension(True)
    conn.load_extension(sqlite_vec.loadable_path())
    for table in ("working_memory", "memory_events"):
        columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
        if {"scope", "session_id"} <= columns:
            conn.execute(
                f'UPDATE "{table}" SET scope = \'global\', '
                "session_id = 'hermes_shared_surface' "
                "WHERE scope IS NOT 'global' "
                "OR session_id IS NOT 'hermes_shared_surface'"
            )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1])
