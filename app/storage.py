import aiosqlite
from typing import Any, Optional


def sqlite_path_from_url(database_url: str) -> str:
    # expects sqlite:////data/app.db
    if not database_url.startswith("sqlite:////"):
        raise ValueError("DATABASE_URL must be sqlite:////<path>")
    return database_url.replace("sqlite:////", "/")


class MessageStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    async def ping(self) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("SELECT 1")
            return True
        except Exception:
            return False

    async def insert_message(self, row: dict[str, Any]) -> tuple[bool, Optional[str]]:
        """
        Returns: (created, error)
        created=True => inserted
        created=False => duplicate
        """
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    INSERT INTO messages(message_id, from_msisdn, to_msisdn, ts, text, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["message_id"],
                        row["from_msisdn"],
                        row["to_msisdn"],
                        row["ts"],
                        row.get("text"),
                        row["created_at"],
                    ),
                )
                await db.commit()
            return True, None
        except aiosqlite.IntegrityError:
            # duplicate message_id (idempotency)
            return False, None
        except Exception as e:
            return False, str(e)

    async def list_messages(
        self,
        limit: int,
        offset: int,
        from_filter: str | None,
        since: str | None,
        q: str | None,
    ) -> tuple[list[dict[str, Any]], int]:
        where = []
        params: list[Any] = []

        if from_filter:
            where.append("from_msisdn = ?")
            params.append(from_filter)

        if since:
            where.append("ts >= ?")
            params.append(since)

        if q:
            where.append("LOWER(COALESCE(text,'')) LIKE ?")
            params.append(f"%{q.lower()}%")

        where_sql = ""
        if where:
            where_sql = "WHERE " + " AND ".join(where)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            total_row = await db.execute(
                f"SELECT COUNT(*) as cnt FROM messages {where_sql}",
                params,
            )
            total = (await total_row.fetchone())["cnt"]

            rows_cur = await db.execute(
                f"""
                SELECT message_id, from_msisdn, to_msisdn, ts, text
                FROM messages
                {where_sql}
                ORDER BY ts ASC, message_id ASC
                LIMIT ? OFFSET ?
                """,
                params + [limit, offset],
            )
            rows = await rows_cur.fetchall()

        data = [
            {
                "message_id": r["message_id"],
                "from": r["from_msisdn"],
                "to": r["to_msisdn"],
                "ts": r["ts"],
                "text": r["text"],
            }
            for r in rows
        ]
        return data, total

    async def stats(self) -> dict[str, Any]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            total_row = await db.execute("SELECT COUNT(*) as cnt FROM messages")
            total_messages = (await total_row.fetchone())["cnt"]

            senders_row = await db.execute("SELECT COUNT(DISTINCT from_msisdn) as cnt FROM messages")
            senders_count = (await senders_row.fetchone())["cnt"]

            top_cur = await db.execute(
                """
                SELECT from_msisdn as sender, COUNT(*) as cnt
                FROM messages
                GROUP BY from_msisdn
                ORDER BY cnt DESC, sender ASC
                LIMIT 10
                """
            )
            top_rows = await top_cur.fetchall()

            minmax_cur = await db.execute(
                "SELECT MIN(ts) as first_ts, MAX(ts) as last_ts FROM messages"
            )
            minmax = await minmax_cur.fetchone()

        return {
            "total_messages": total_messages,
            "senders_count": senders_count,
            "messages_per_sender": [{"from": r["sender"], "count": r["cnt"]} for r in top_rows],
            "first_message_ts": minmax["first_ts"],
            "last_message_ts": minmax["last_ts"],
        }
