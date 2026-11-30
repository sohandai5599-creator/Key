import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from database.db import Database


class RedemptionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / 'redemption.sqlite')
        self.enterContext(patch('database.db.BASE_URL', 'http://localhost'))
        await self.db.init_db()
        self.key = await self.db.create_key(duration_seconds=3600)

    async def redeem(self, user='owner', guild='server', grant=None):
        return await self.db.redeem_key(self.key['key_string'], user, user, guild, 'role', grant_role=grant)

    async def test_failed_discord_grant_does_not_consume_key(self):
        grant = AsyncMock(return_value=False)
        result = await self.redeem(grant=grant)
        self.assertFalse(result['success'])
        key = await self.db.get_key(self.key['key_string'])
        self.assertEqual(key['status'], 'unused')
        self.assertIsNone(key['redeemed_by_user_id'])
        self.assertIsNone(key['expires_at'])
        grant.return_value = True
        self.assertTrue((await self.redeem(grant=grant))['success'])

    async def test_discord_exception_does_not_consume_key(self):
        result = await self.redeem(grant=AsyncMock(side_effect=RuntimeError('Discord unavailable')))
        self.assertFalse(result['success'])
        self.assertEqual((await self.db.get_key(self.key['key_string']))['status'], 'unused')

    async def test_owner_can_restore_role_without_extending_expiry(self):
        # Reproduce the old bug: active DB record without a delivered role.
        original = await self.redeem()
        grant = AsyncMock(return_value=True)
        restored = await self.redeem(grant=grant)
        self.assertTrue(restored['success'])
        self.assertTrue(restored['restored'])
        self.assertEqual(restored['expires_at'], original['expires_at'])
        grant.assert_awaited_once_with('role')

    async def test_another_user_or_server_cannot_reuse_active_key(self):
        await self.redeem()
        grant = AsyncMock(return_value=True)
        self.assertFalse((await self.redeem(user='someone-else', grant=grant))['success'])
        self.assertFalse((await self.redeem(guild='another-server', grant=grant))['success'])
        grant.assert_not_awaited()

    async def test_expired_and_revoked_keys_cannot_restore_access(self):
        await self.redeem()
        import aiosqlite
        async with aiosqlite.connect(self.db.db_path) as connection:
            await connection.execute('UPDATE keys SET expires_at = ?', (int(time.time()) - 1,))
            await connection.commit()
        grant = AsyncMock(return_value=True)
        self.assertFalse((await self.redeem(grant=grant))['success'])
        await self.db.revoke_key(self.key['key_string'])
        self.assertFalse((await self.redeem(grant=grant))['success'])
        grant.assert_not_awaited()

    async def test_competing_redemptions_only_grant_one_user(self):
        async def grant(role_id):
            await asyncio.sleep(0.02)
            return True
        callback = AsyncMock(side_effect=grant)
        results = await asyncio.gather(self.redeem(user='first', grant=callback), self.redeem(user='second', grant=callback))
        self.assertEqual(sum(bool(result['success']) for result in results), 1)
        self.assertEqual(callback.await_count, 1)

    async def test_simultaneous_owner_retries_do_not_extend_time(self):
        grant = AsyncMock(return_value=True)
        results = await asyncio.gather(self.redeem(grant=grant), self.redeem(grant=grant))
        self.assertTrue(all(result['success'] for result in results))
        self.assertEqual(results[0]['expires_at'], results[1]['expires_at'])
        self.assertEqual(sum(bool(result['restored']) for result in results), 1)

    async def test_bot_preflight_blocks_redemption_before_grant(self):
        from bot.client import KeyHubBot
        role = SimpleNamespace(managed=False, is_default=lambda: False)
        guild = SimpleNamespace(get_role=lambda role_id: role, me=SimpleNamespace(guild_permissions=SimpleNamespace(manage_roles=False)))
        bot = SimpleNamespace(get_guild=lambda guild_id: guild)
        with patch('bot.client.db', self.db):
            result = await KeyHubBot.redeem_access_key(bot, self.key['key_string'], '123', 'owner', '456', '789')
        self.assertFalse(result['success'])
        self.assertEqual((await self.db.get_key(self.key['key_string']))['status'], 'unused')

    async def test_role_grant_uses_fresh_discord_member(self):
        from bot.client import KeyHubBot
        role = SimpleNamespace(name='Access')
        member = SimpleNamespace(id=123, roles=[], add_roles=AsyncMock())
        guild = SimpleNamespace(get_role=lambda role_id: role, fetch_member=AsyncMock(return_value=member))
        bot = SimpleNamespace(get_guild=lambda guild_id: guild)
        self.assertTrue(await KeyHubBot.add_role_to_user(bot, 456, 123, 789))
        guild.fetch_member.assert_awaited_once_with(123)
        member.add_roles.assert_awaited_once()


if __name__ == '__main__':
    unittest.main()
