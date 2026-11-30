import asyncio
import aiosqlite
import secrets
import string
import time
from typing import Optional, List, Dict, Any
from config import DB_PATH, KEY_PREFIX, DEFAULT_KEY_DURATION_SECONDS, BASE_URL


def generate_random_key(prefix: str = KEY_PREFIX) -> str:
    """Generate a clean, readable key e.g. KH-9F2B-4A7C-8E1D"""
    chars = string.ascii_uppercase + string.digits
    # Exclude ambiguous characters like O, 0, I, 1 for better user experience
    safe_chars = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    part1 = "".join(secrets.choice(safe_chars) for _ in range(4))
    part2 = "".join(secrets.choice(safe_chars) for _ in range(4))
    part3 = "".join(secrets.choice(safe_chars) for _ in range(4))
    return f"{prefix}-{part1}-{part2}-{part3}"


class Database:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path

    async def init_db(self):
        """Initialize database schema with tables and indexes"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("""
                CREATE TABLE IF NOT EXISTS keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_string TEXT UNIQUE NOT NULL,
                    duration_seconds INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'unused', -- 'unused', 'active', 'expired', 'revoked'
                    created_at INTEGER NOT NULL,
                    redeemed_at INTEGER DEFAULT NULL,
                    expires_at INTEGER DEFAULT NULL,
                    redeemed_by_user_id TEXT DEFAULT NULL,
                    redeemed_by_username TEXT DEFAULT NULL,
                    guild_id TEXT DEFAULT NULL,
                    role_id TEXT DEFAULT NULL,
                    created_by TEXT DEFAULT 'lootlabs_web',
                    notes TEXT DEFAULT NULL
                );
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS lootlabs_sessions (
                    session_id TEXT PRIMARY KEY,
                    ip_address TEXT,
                    user_agent TEXT,
                    created_at INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'completed', 'claimed'
                    completed_at INTEGER DEFAULT NULL,
                    claimed_key TEXT DEFAULT NULL
                );
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS system_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_hwids (
                    user_id TEXT PRIMARY KEY,
                    hwid TEXT,
                    last_reset INTEGER
                );
            """)


            # Replace legacy defaults once, preserving custom panel text.
            cursor = await db.execute("SELECT value FROM system_settings WHERE key = '_spray_panel_migrated'")
            if await cursor.fetchone() is None:
                for key, old, new in [
                    ("script_name", "Chautari fishing", "Spray Key"),
                    ("panel_title", "LuaProtect Panel", "Spray Key Panel"),
                    ("panel_header", "LuaProtect", "Spray Key"),
                    ("panel_footer", "LuaProtect Management System", "Spray Key Management System"),
                ]:
                    await db.execute("UPDATE system_settings SET value = ? WHERE key = ? AND value = ?", (new, key, old))
                await db.execute("INSERT INTO system_settings (key, value) VALUES ('_spray_panel_migrated', '1')")

            # Create performance indexes
            await db.execute("CREATE INDEX IF NOT EXISTS idx_keys_string ON keys(key_string);")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_keys_status ON keys(status);")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_keys_expires_at ON keys(expires_at);")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_keys_user ON keys(redeemed_by_user_id);")

            await db.commit()

    async def create_key(
        self,
        duration_seconds: int = DEFAULT_KEY_DURATION_SECONDS,
        created_by: str = "lootlabs_web",
        notes: Optional[str] = None,
        custom_key: Optional[str] = None,
        role_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Create a new unredeemed key"""
        now = int(time.time())
        key_str = custom_key.strip().upper() if custom_key else generate_random_key()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            # If custom key already exists, raise error or re-generate
            for _ in range(5):
                try:
                    cursor = await db.execute(
                        """
                        INSERT INTO keys (
                            key_string, duration_seconds, status, created_at, created_by, notes, role_id
                        ) VALUES (?, ?, 'unused', ?, ?, ?, ?)
                        """,
                        (key_str, duration_seconds, now, created_by, notes, role_id)
                    )
                    await db.commit()
                    key_id = cursor.lastrowid
                    return await self.get_key_by_id(key_id)
                except aiosqlite.IntegrityError:
                    if custom_key:
                        raise ValueError(f"Key '{custom_key}' already exists.")
                    key_str = generate_random_key()
            raise RuntimeError("Failed to generate unique key after 5 attempts.")


    async def get_key(self, key_string: str) -> Optional[Dict[str, Any]]:
        """Get key details by key string"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM keys WHERE key_string = ?", (key_string.strip().upper(),)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def get_key_by_id(self, key_id: int) -> Optional[Dict[str, Any]]:
        """Get key details by ID"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM keys WHERE id = ?", (key_id,)) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def get_active_key_by_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Check if user currently has an active non-expired key"""
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM keys 
                WHERE redeemed_by_user_id = ? 
                  AND status = 'active' 
                  AND expires_at > ?
                ORDER BY expires_at DESC LIMIT 1
                """,
                (str(user_id), now)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def redeem_key(
        self,
        key_string: str,
        user_id: str,
        username: str,
        guild_id: str,
        role_id: str,
        grant_role=None,
    ) -> Dict[str, Any]:
        """Serialize redemption, confirm role delivery, and safely retry grants."""
        # Populate a key fetched from the web before taking the write lock.
        if not await self.get_key(key_string):
            return {"success": False, "error": "Invalid key: Key does not exist."}
        user_id, guild_id, role_id = str(user_id), str(guild_id), str(role_id)
        async with aiosqlite.connect(self.db_path, timeout=30) as connection:
            connection.row_factory = aiosqlite.Row
            await connection.execute("BEGIN IMMEDIATE")
            cursor = await connection.execute(
                "SELECT * FROM keys WHERE key_string = ?", (key_string.strip().upper(),)
            )
            row = await cursor.fetchone()
            if row is None:
                return {"success": False, "error": "Invalid key: Key does not exist."}
            key = dict(row)
            now = int(time.time())
            restored = key["status"] == "active"
            if restored:
                if key.get("redeemed_by_user_id") != user_id or key.get("guild_id") != guild_id:
                    return {"success": False, "error": "This key has already been redeemed by another user or in another server."}
                if not key.get("expires_at") or key["expires_at"] <= now:
                    return {"success": False, "error": "This key has already expired."}
            elif key["status"] != "unused":
                return {"success": False, "error": f"This key is {key['status']} and cannot be redeemed."}

            final_role_id = str(key.get("role_id") or role_id)
            if grant_role is not None:
                try:
                    granted = await grant_role(final_role_id)
                except Exception:
                    granted = False
                if not granted:
                    return {"success": False, "error": "Discord could not grant the access role. Your key was not changed. Please retry or ask an administrator to check the bot's role permissions."}

            if restored:
                return {
                    "success": True, "key": key, "restored": True,
                    "extended": False, "duration_seconds": key["duration_seconds"],
                    "expires_at": key["expires_at"], "role_id": final_role_id,
                }

            cursor = await connection.execute(
                "SELECT MAX(expires_at) AS expires_at FROM keys "
                "WHERE redeemed_by_user_id = ? AND guild_id = ? AND role_id = ? "
                "AND status = 'active' AND expires_at > ?",
                (user_id, guild_id, final_role_id, now),
            )
            active = await cursor.fetchone()
            active_expiry = active["expires_at"]
            duration = key["duration_seconds"]
            new_expires_at = (active_expiry or now) + duration
            await connection.execute(
                "UPDATE keys SET status = 'active', redeemed_at = ?, expires_at = ?, "
                "redeemed_by_user_id = ?, redeemed_by_username = ?, guild_id = ?, role_id = ? "
                "WHERE id = ? AND status = 'unused'",
                (now, new_expires_at, user_id, username, guild_id, final_role_id, key["id"]),
            )
            await connection.commit()

        updated_key = await self.get_key_by_id(key["id"])
        sync = getattr(self, "_sync_redeem_remote", None)
        if sync is not None and BASE_URL and not BASE_URL.startswith(("http://localhost", "http://127.0.0.1")):
            asyncio.create_task(sync(key_string, user_id, username, guild_id, final_role_id))
        return {
            "success": True, "key": updated_key, "restored": False,
            "extended": bool(active_expiry), "duration_seconds": duration,
            "expires_at": new_expires_at, "role_id": final_role_id,
        }


    async def get_expired_keys_to_revoke(self) -> List[Dict[str, Any]]:
        """Get all active keys whose expires_at timestamp has passed"""
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM keys 
                WHERE status = 'active' 
                  AND expires_at IS NOT NULL 
                  AND expires_at <= ?
                """,
                (now,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def mark_key_expired(self, key_id: int):
        """Mark a key as expired in the database"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE keys SET status = 'expired' WHERE id = ?", (key_id,)
            )
            await db.commit()

    async def revoke_key(self, key_string: str, reason: str = "Admin Revocation") -> Optional[Dict[str, Any]]:
        """Revoke a key immediately"""
        key = await self.get_key(key_string)
        if not key:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE keys SET status = 'revoked', notes = ? WHERE id = ?",
                (f"Revoked: {reason}", key["id"])
            )
            await db.commit()
        return await self.get_key_by_id(key["id"])

    async def delete_key(self, key_id: int) -> bool:
        """Delete a key from database"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("DELETE FROM keys WHERE id = ?", (key_id,))
            await db.commit()
            return cursor.rowcount > 0

    async def get_all_keys(
        self,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
        search: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch paginated keys with optional filter and search for Admin Dashboard"""
        query = "SELECT * FROM keys WHERE 1=1"
        count_query = "SELECT COUNT(*) as count FROM keys WHERE 1=1"
        params: List[Any] = []

        if status and status != "all":
            query += " AND status = ?"
            count_query += " AND status = ?"
            params.append(status)

        if search:
            query += " AND (key_string LIKE ? OR redeemed_by_username LIKE ? OR redeemed_by_user_id LIKE ?)"
            count_query += " AND (key_string LIKE ? OR redeemed_by_username LIKE ? OR redeemed_by_user_id LIKE ?)"
            search_pattern = f"%{search.strip()}%"
            params.extend([search_pattern, search_pattern, search_pattern])

        query += " ORDER BY id DESC LIMIT ? OFFSET ?"
        exec_params = list(params)
        exec_params.extend([limit, offset])

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(count_query, params) as cursor:
                total_count = (await cursor.fetchone())["count"]

            async with db.execute(query, exec_params) as cursor:
                rows = await cursor.fetchall()
                keys = [dict(r) for r in rows]

        return {"total": total_count, "keys": keys, "limit": limit, "offset": offset}

    async def get_system_stats(self) -> Dict[str, Any]:
        """Get aggregate metrics for dashboard"""
        now = int(time.time())
        today_start = now - (now % 86400)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT
                    COUNT(*) as total_keys,
                    SUM(CASE WHEN status = 'unused' THEN 1 ELSE 0 END) as unused_keys,
                    SUM(CASE WHEN status = 'active' AND expires_at > ? THEN 1 ELSE 0 END) as active_keys,
                    SUM(CASE WHEN status = 'expired' OR (status = 'active' AND expires_at <= ?) THEN 1 ELSE 0 END) as expired_keys,
                    SUM(CASE WHEN status = 'revoked' THEN 1 ELSE 0 END) as revoked_keys,
                    SUM(CASE WHEN redeemed_at >= ? THEN 1 ELSE 0 END) as redeemed_today
                FROM keys
            """, (now, now, today_start)) as cursor:
                row = await cursor.fetchone()
                return {
                    "total_keys": row["total_keys"] or 0,
                    "unused_keys": row["unused_keys"] or 0,
                    "active_keys": row["active_keys"] or 0,
                    "expired_keys": row["expired_keys"] or 0,
                    "revoked_keys": row["revoked_keys"] or 0,
                    "redeemed_today": row["redeemed_today"] or 0
                }

    # --- System Settings & HWID Management ---
    async def get_setting(self, key: str, default: Optional[str] = None) -> str:
        """Get configuration setting from database"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT value FROM system_settings WHERE key = ?", (key,)) as cursor:
                row = await cursor.fetchone()
                return row["value"] if row else (default or "")

    async def set_setting(self, key: str, value: str):
        """Set configuration setting in database"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)",
                (key, str(value))
            )
            await db.commit()

    async def set_settings(self, settings: Dict[str, str]):
        """Save a complete panel edit in one transaction."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.executemany(
                "INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)",
                list(settings.items()),
            )
            await db.commit()

    async def get_all_settings(self) -> Dict[str, str]:
        """Fetch all dynamic settings as a dictionary"""
        defaults = {
            "script_name": "Spray Key",
            "panel_title": "Spray Key Panel",
            "panel_header": "Spray Key",
            "panel_footer": "Spray Key Management System",
            "panel_color": "#5865F2",
        }
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT key, value FROM system_settings") as cursor:
                rows = await cursor.fetchall()
                for r in rows:
                    defaults[r["key"]] = r["value"]
        return defaults

    async def reset_user_hwid(self, user_id: str) -> Dict[str, Any]:
        """Reset or clear HWID for a user"""
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO user_hwids (user_id, hwid, last_reset) VALUES (?, NULL, ?)",
                (str(user_id), now)
            )
            await db.commit()
        return {"success": True, "reset_at": now}

    # --- LootLabs Session Handling ---

    async def create_lootlabs_session(self, ip_address: str, user_agent: str) -> str:
        """Create a new verification session token"""
        session_id = secrets.token_urlsafe(24)
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO lootlabs_sessions (session_id, ip_address, user_agent, created_at, status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (session_id, ip_address, user_agent, now)
            )
            await db.commit()
        return session_id

    async def get_lootlabs_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve session record"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM lootlabs_sessions WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def complete_lootlabs_session(self, session_id: str, key_string: str) -> bool:
        """Mark session completed and attach key"""
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                UPDATE lootlabs_sessions
                SET status = 'completed', completed_at = ?, claimed_key = ?
                WHERE session_id = ? AND status = 'pending'
                """,
                (now, key_string, session_id)
            )
            await db.commit()
            return cursor.rowcount > 0


# Global database instance
db = Database()
