import asyncio
import logging
import time
from typing import Optional

import discord
from discord.ext import commands, tasks

from config import (
    DISCORD_BOT_TOKEN,
    DISCORD_GUILD_ID,
    DISCORD_ROLE_ID,
    DISCORD_LOG_CHANNEL_ID,
    BASE_URL,
)
from database.db import db

logger = logging.getLogger("KeyHubBot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


class KeyHubBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True          # Required for role assignments
        intents.guilds = True
        intents.message_content = True

        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None
        )
        self.default_guild_id = DISCORD_GUILD_ID
        self.default_role_id = DISCORD_ROLE_ID
        self.log_channel_id = DISCORD_LOG_CHANNEL_ID

    async def setup_hook(self):
        # Load cogs
        from bot.cogs.key_system import KeySystemCog, SprayKeyPanelView
        await self.add_cog(KeySystemCog(self))
        logger.info("Loaded KeySystemCog.")

        # Register persistent panel view so buttons never expire across restarts
        self.add_view(SprayKeyPanelView(self))
        logger.info("Registered persistent SprayKeyPanelView.")

        # Start expiration background loop
        self.check_expired_keys_loop.start()
        logger.info("Started background expiration loop (interval: 30 seconds).")

    async def on_ready(self):
        logger.info(f"Bot logged in as {self.user} (ID: {self.user.id})")

        # Sync application commands directly to ALL connected guilds for INSTANT visibility
        try:
            guild_count = 0
            for guild in self.guilds:
                try:
                    self.tree.copy_global_to(guild=guild)
                    synced = await self.tree.sync(guild=guild)
                    logger.info(f"✅ Instantly synced {len(synced)} slash commands directly to Guild '{guild.name}' ({guild.id})")
                    guild_count += 1
                except Exception as ge:
                    logger.warning(f"Could not sync to guild '{guild.name}': {ge}")

            # Also sync globally as fallback
            global_synced = await self.tree.sync()
            logger.info(f"Synced {len(global_synced)} global slash commands (Active in {guild_count} guild(s))")

        except Exception as e:
            logger.error(f"Error syncing slash commands: {e}")

        # Set rich presence activity
        activity = discord.Activity(
            type=discord.ActivityType.watching,
            name=f"/panel | Spray Key"
        )
        await self.change_presence(status=discord.Status.online, activity=activity)

    async def on_guild_join(self, guild: discord.Guild):
        """Immediately sync commands whenever the bot joins a new server"""
        logger.info(f"Joined new guild: {guild.name} (ID: {guild.id}). Syncing slash commands...")
        try:
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(f"✅ Synced {len(synced)} slash commands to newly joined guild '{guild.name}'")
        except Exception as e:
            logger.warning(f"Failed to sync on guild join: {e}")

    def get_available_roles(self):
        """Returns all roles from connected Discord servers for the web dashboard dropdown"""
        roles_list = []
        for guild in self.guilds:
            for r in guild.roles:
                if not r.is_default():  # exclude @everyone
                    roles_list.append({
                        "id": str(r.id),
                        "name": r.name,
                        "guild_name": guild.name,
                        "guild_id": str(guild.id),
                        "color": f"#{r.color.value:06x}" if r.color.value else "#99aab5"
                    })
        return roles_list

    async def send_panel_to_channel(self, channel_id: int) -> dict:

        """Sends the Spray Key interactive panel into a specific Discord channel"""
        try:
            channel = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
            if not channel:
                return {"success": False, "error": f"Channel ID {channel_id} not found."}

            from bot.cogs.key_system import SprayKeyPanelView
            settings = await db.get_all_settings()
            header = settings.get("panel_header", "Spray Key")
            title = settings.get("panel_title", "Spray Key Panel")
            script_name = settings.get("script_name", "Spray Key")
            footer = settings.get("panel_footer", "Spray Key Management System")

            embed = discord.Embed(
                title=title,
                description=f"Manage your key for **{script_name}** below.",
                color=discord.Color.from_rgb(88, 101, 242)
            )
            embed.set_author(name=header)
            embed.set_footer(text=footer)

            view = SprayKeyPanelView(self)
            msg = await channel.send(embed=embed, view=view)
            return {"success": True, "message_id": str(msg.id), "channel_name": channel.name}
        except Exception as e:
            logger.error(f"Failed to send panel to channel {channel_id}: {e}")
            return {"success": False, "error": str(e)}

    async def add_role_to_user(
        self,
        guild_id: int,
        user_id: int,
        role_id: int,
        reason: str = "KeyHub: Key Redeemed"
    ) -> bool:
        """Helper to add target role to a guild member"""
        guild = self.get_guild(guild_id)
        if not guild:
            try:
                guild = await self.fetch_guild(guild_id)
            except Exception as e:
                logger.error(f"Guild {guild_id} not found: {e}")
                return False

        role = guild.get_role(role_id)
        if not role:
            logger.error(f"Role {role_id} not found in guild {guild.name}")
            return False

        try:
            member = await guild.fetch_member(user_id)
        except Exception as e:
            logger.error(f"Could not fetch member {user_id}: {e}")
            return False

        try:
            if role not in member.roles:
                await member.add_roles(role, reason=reason)
                logger.info(f"Added role '{role.name}' to user {member} ({member.id})")
            return True
        except discord.Forbidden:
            logger.error(f"Bot lacks 'Manage Roles' permission or the role is higher than the bot's highest role!")
            return False
        except Exception as e:
            logger.error(f"Failed to add role: {e}")
            return False

    async def redeem_access_key(self, key_string, user_id, username, guild_id, role_id):
        """Validate Discord access before consuming a key; retry existing grants."""
        guild = self.get_guild(int(guild_id))
        if guild is None:
            return {"success": False, "error": "The bot is not connected to this server. Your key was not used."}
        role = guild.get_role(int(role_id))
        member = guild.me
        if role is None or role.is_default() or role.managed:
            return {"success": False, "error": "The access role cannot be assigned. Ask an administrator to configure a normal server role."}
        if member is None or not member.guild_permissions.manage_roles:
            return {"success": False, "error": "The bot needs Manage Roles permission. Your key was not used."}
        if member.top_role <= role:
            return {"success": False, "error": f"Move the bot's role above {role.name} in Server Settings > Roles, then retry this key."}

        async def grant(final_role_id):
            return await self.add_role_to_user(
                int(guild_id), int(user_id), int(final_role_id),
                reason="Spray Key: access key redemption",
            )

        return await db.redeem_key(
            key_string=key_string, user_id=str(user_id), username=username,
            guild_id=str(guild_id), role_id=str(role_id), grant_role=grant,
        )

    async def remove_role_from_user(
        self,
        guild_id: int,
        user_id: int,
        role_id: int,
        reason: str = "KeyHub: Key Expired"
    ) -> bool:
        """Helper to remove role from a guild member"""
        guild = self.get_guild(guild_id)
        if not guild:
            try:
                guild = await self.fetch_guild(guild_id)
            except Exception:
                return False

        role = guild.get_role(role_id)
        if not role:
            return False

        try:
            member = guild.get_member(user_id) or await guild.fetch_member(user_id)
        except Exception:
            return False

        try:
            if role in member.roles:
                await member.remove_roles(role, reason=reason)
                logger.info(f"Removed role '{role.name}' from user {member} ({member.id}) [Reason: {reason}]")
            return True
        except Exception as e:
            logger.error(f"Failed to remove role: {e}")
            return False

    @tasks.loop(seconds=30)
    async def check_expired_keys_loop(self):
        """
        Background task running every 30s:
        - Finds active keys where expires_at <= now
        - Removes role from Discord user
        - Marks key expired in DB
        - Sends DM notification
        """
        try:
            expired_keys = await db.get_expired_keys_to_revoke()
            if not expired_keys:
                return

            for key in expired_keys:
                key_id = key["id"]
                key_str = key["key_string"]
                user_id_str = key.get("redeemed_by_user_id")
                guild_id_str = key.get("guild_id") or str(self.default_guild_id)
                role_id_str = key.get("role_id") or str(self.default_role_id)

                if user_id_str and guild_id_str and role_id_str:
                    uid = int(user_id_str)
                    gid = int(guild_id_str)
                    rid = int(role_id_str)

                    # Remove the role
                    await self.remove_role_from_user(
                        guild_id=gid,
                        user_id=uid,
                        role_id=rid,
                        reason="Key duration expired"
                    )

                    # Send notification DM to the user
                    try:
                        user = self.get_user(uid) or await self.fetch_user(uid)
                        if user:
                            dm_embed = discord.Embed(
                                title="⏰ Your Access Key Has Expired",
                                description=(
                                    f"Your 1-hour access key (`{key_str}`) has ended, and your role has been automatically removed.\n\n"
                                    f"You can get a brand new free key anytime by completing a quick checkpoint!"
                                ),
                                color=discord.Color.orange()
                            )
                            dm_embed.add_field(name="🔑 Key", value=f"`{key_str}`", inline=True)
                            dm_embed.add_field(name="🌐 Get New Key", value=f"[Click Here to Generate]({BASE_URL})", inline=True)
                            dm_embed.set_footer(text="Spray Key / KeyHub Automated Access System")
                            await user.send(embed=dm_embed)
                    except Exception:
                        pass

                    # Send log to Discord channel if configured
                    if self.log_channel_id:
                        try:
                            channel = self.get_channel(self.log_channel_id) or await self.fetch_channel(self.log_channel_id)
                            if channel:
                                log_embed = discord.Embed(
                                    title="Role Revoked (Key Expired)",
                                    color=discord.Color.red(),
                                    timestamp=discord.utils.utcnow()
                                )
                                log_embed.add_field(name="User", value=f"<@{uid}> (`{uid}`)", inline=True)
                                log_embed.add_field(name="Key", value=f"`{key_str}`", inline=True)
                                log_embed.add_field(name="Role Removed", value=f"<@&{rid}>", inline=True)
                                await channel.send(embed=log_embed)
                        except Exception as e:
                            logger.error(f"Could not send to log channel: {e}")

                # Mark key as expired in database
                await db.mark_key_expired(key_id)
                logger.info(f"Marked key '{key_str}' as expired in database.")

        except Exception as e:
            logger.error(f"Error in check_expired_keys_loop: {e}", exc_info=True)

    @check_expired_keys_loop.before_loop
    async def before_check_loop(self):
        await self.wait_until_ready()


bot = KeyHubBot()
