import time
import discord
from discord import app_commands
from discord.ext import commands

from config import (
    DISCORD_GUILD_ID,
    DISCORD_ROLE_ID,
    DISCORD_LOG_CHANNEL_ID,
    DISCORD_ADMIN_ROLE_ID,
    BASE_URL,
    DISCORD_INVITE_URL,
)
from database.db import db


class RedeemModal(discord.ui.Modal, title="Redeem Access Key"):
    """Interactive popup modal when user clicks 'Redeem Key' button"""
    key_input = discord.ui.TextInput(
        label="Access Key",
        placeholder="Enter your key (e.g. KH-XXXX-XXXX-XXXX)",
        min_length=5,
        max_length=40,
        required=True
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        key_str = self.key_input.value.strip().upper()
        user = interaction.user
        guild = interaction.guild

        if not guild:
            await interaction.followup.send("⚠️ Please use this panel inside a Discord server.", ephemeral=True)
            return

        setting_role_id = await db.get_setting("role_id", str(self.bot.default_role_id or DISCORD_ROLE_ID or ""))
        key_record = await db.get_key(key_str)
        target_role_id = int(key_record["role_id"]) if key_record and key_record.get("role_id") and key_record["role_id"].isdigit() else (int(setting_role_id) if setting_role_id.isdigit() else 0)

        if not target_role_id:
            await interaction.followup.send("❌ Error: Target role is not configured! Please select a role on the Web Dashboard (/admin).", ephemeral=True)
            return

        role = guild.get_role(target_role_id)
        if not role:
            await interaction.followup.send(f"❌ Error: Role ID `{target_role_id}` was not found on this server. Please select a valid role on the Web Dashboard.", ephemeral=True)
            return


        # Attempt redemption in database
        result = await db.redeem_key(
            key_string=key_str,
            user_id=str(user.id),
            username=str(user),
            guild_id=str(guild.id),
            role_id=str(target_role_id)
        )

        if not result["success"]:
            embed = discord.Embed(
                title="❌ Redemption Failed",
                description=f"**{result['error']}**",
                color=discord.Color.red()
            )
            embed.add_field(name="🔑 Key Entered", value=f"`{key_str}`", inline=False)
            embed.add_field(name="Need a valid key?", value=f"[Click here to generate a fresh 1-hour key]({BASE_URL})", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        # Add role to user
        added = await self.bot.add_role_to_user(
            guild_id=guild.id,
            user_id=user.id,
            role_id=target_role_id,
            reason=f"KeyHub: Redeemed key {key_str}"
        )

        if not added:
            await interaction.followup.send(
                "⚠️ Key redeemed in database, but could not grant role! "
                "Ensure the bot's role is positioned **higher** than the target role in Server Settings -> Roles, "
                "and that the bot has 'Manage Roles' permission.",
                ephemeral=True
            )
            return

        expires_at = result["expires_at"]
        duration_hours = round(result["duration_seconds"] / 3600, 1)
        extended = result.get("extended", False)

        embed = discord.Embed(
            title="🎉 Key Successfully Redeemed!",
            description=(
                f"Welcome <@{user.id}>! Your access has been activated.\n"
                f"{'**Your existing active key time was extended!**' if extended else ''}"
            ),
            color=discord.Color.green()
        )
        embed.add_field(name="🔑 Key", value=f"`{key_str}`", inline=True)
        embed.add_field(name="🎭 Role", value=role.mention, inline=True)
        embed.add_field(name="⏳ Duration", value=f"`{duration_hours} Hour(s)`", inline=True)
        embed.add_field(name="⏰ Expiration Time", value=f"<t:{expires_at}:F> (<t:{expires_at}:R>)", inline=False)
        embed.set_footer(text="Your role will be automatically removed once this key expires.")

        await interaction.followup.send(embed=embed, ephemeral=True)


class LuaProtectPanelView(discord.ui.View):
    """Persistent interactive panel matching LuaProtect style with buttons"""
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Redeem Key", style=discord.ButtonStyle.primary, emoji="🔑", custom_id="panel_btn_redeem")

    async def redeem_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Opens popup modal to redeem key"""
        modal = RedeemModal(self.bot)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Reset HWID", style=discord.ButtonStyle.secondary, emoji="🔄", custom_id="panel_btn_resethwid")
    async def reset_hwid_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Allows user to reset their linked HWID"""
        await interaction.response.defer(ephemeral=True)
        res = await db.reset_user_hwid(str(interaction.user.id))
        embed = discord.Embed(
            title="🔄 HWID Reset Successfully",
            description=(
                f"Your hardware ID binding for <@{interaction.user.id}> has been reset.\n"
                "You can now run your script on your new PC or executor."
            ),
            color=discord.Color.blue()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @discord.ui.button(label="Get Loadstring", style=discord.ButtonStyle.success, emoji="📜", custom_id="panel_btn_loadstring")
    async def get_loadstring_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Delivers script loadstring if user holds an active key"""
        await interaction.response.defer(ephemeral=True)
        active_key = await db.get_active_key_by_user(str(interaction.user.id))

        if not active_key:
            embed = discord.Embed(
                title="🔒 Access Required",
                description=(
                    "You do not currently have an active key!\n\n"
                    "Please click **Get Key** to generate a free 1-hour access key, then click **Redeem Key** above."
                ),
                color=discord.Color.orange()
            )
            embed.add_field(name="🌐 Key Generator", value=f"[Click here to get a key via LootLabs]({BASE_URL})")
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        settings = await db.get_all_settings()
        loadstring_code = settings.get("loadstring", 'loadstring(game:HttpGet("https://raw.githubusercontent.com/keyhub/loader.lua"))()')
        script_name = settings.get("script_name", "Chautari fishing")

        embed = discord.Embed(
            title=f"📜 Script Loadstring - {script_name}",
            description="Copy the script below and paste it into your executor:",
            color=discord.Color.green()
        )
        embed.add_field(
            name="Lua Loadstring",
            value=f"```lua\n{loadstring_code}\n```",
            inline=False
        )
        embed.add_field(name="⏳ Key Expires In", value=f"<t:{active_key['expires_at']}:R>", inline=True)
        embed.set_footer(text="Keep your key active to maintain script access.")

        await interaction.followup.send(embed=embed, ephemeral=True)

    @discord.ui.button(label="Key Info", style=discord.ButtonStyle.secondary, emoji="ℹ️", custom_id="panel_btn_keyinfo")
    async def key_info_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Displays user's active key status"""
        await interaction.response.defer(ephemeral=True)
        active_key = await db.get_active_key_by_user(str(interaction.user.id))

        if not active_key:
            embed = discord.Embed(
                title="🔍 No Active Key",
                description="You do not currently hold an active access key.",
                color=discord.Color.orange()
            )
            embed.add_field(name="Generate Key", value=f"[Click here to get a free 1-Hour key]({BASE_URL})")
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        expires_at = active_key["expires_at"]
        role_mention = f"<@&{active_key['role_id']}>" if active_key.get("role_id") else "Access Role"

        embed = discord.Embed(
            title="🛡️ Your Key Information",
            color=discord.Color.brand_green()
        )
        embed.add_field(name="🔑 Key", value=f"`{active_key['key_string']}`", inline=True)
        embed.add_field(name="🎭 Role", value=role_mention, inline=True)
        embed.add_field(name="⏳ Time Remaining", value=f"<t:{expires_at}:R>", inline=True)
        embed.add_field(name="⏰ Expiration Date", value=f"<t:{expires_at}:F>", inline=False)
        embed.set_footer(text="Automated key revocation will remove the role once expired.")
        await interaction.followup.send(embed=embed, ephemeral=True)


class KeySystemCog(commands.Cog):
    """Commands and panel sender for KeyHub / LuaProtect"""

    def __init__(self, bot):
        self.bot = bot

    def is_admin(self, interaction: discord.Interaction) -> bool:
        """Check if user has Administrator permission or Admin role"""
        if interaction.user.guild_permissions.administrator:
            return True
        if DISCORD_ADMIN_ROLE_ID:
            role_ids = [r.id for r in interaction.user.roles]
            if DISCORD_ADMIN_ROLE_ID in role_ids:
                return True
        return False

    async def create_panel_embed(self) -> discord.Embed:
        """Builds the LuaProtect embed using current web/db settings"""
        settings = await db.get_all_settings()
        header = settings.get("panel_header", "LuaProtect")
        title = settings.get("panel_title", "LuaProtect Panel")
        script_name = settings.get("script_name", "Chautari fishing")
        footer = settings.get("panel_footer", "LuaProtect Management System")

        embed = discord.Embed(
            title=title,
            description=f"Manage your key for **{script_name}** below.",
            color=discord.Color.from_rgb(88, 101, 242)
        )
        embed.set_author(name=header)
        embed.set_footer(text=footer)
        return embed

    # ==========================================
    # PANEL COMMANDS
    # ==========================================

    @app_commands.command(name="panel", description="Post the LuaProtect interactive key management panel")
    async def panel_command(self, interaction: discord.Interaction):
        """Sends the LuaProtect panel with interactive buttons"""
        if not self.is_admin(interaction):
            await interaction.response.send_message("⛔ Only administrators can send the panel.", ephemeral=True)
            return

        embed = await self.create_panel_embed()
        view = LuaProtectPanelView(self.bot)
        await interaction.channel.send(embed=embed, view=view)
        await interaction.response.send_message("✅ Panel successfully deployed to this channel!", ephemeral=True)

    @app_commands.command(name="sendpanel", description="Send the interactive panel to a specific channel")
    @app_commands.describe(channel="The channel where the panel should be posted")
    async def sendpanel_command(self, interaction: discord.Interaction, channel: discord.TextChannel):
        """Sends panel to target channel"""
        if not self.is_admin(interaction):
            await interaction.response.send_message("⛔ Only administrators can send the panel.", ephemeral=True)
            return

        embed = await self.create_panel_embed()
        view = LuaProtectPanelView(self.bot)
        await channel.send(embed=embed, view=view)
        await interaction.response.send_message(f"✅ Panel sent to {channel.mention}!", ephemeral=True)

    # Prefix command fallback for instant access: !panel
    @commands.command(name="panel")
    @commands.has_permissions(administrator=True)
    async def prefix_panel(self, ctx):
        embed = await self.create_panel_embed()
        view = LuaProtectPanelView(self.bot)
        await ctx.send(embed=embed, view=view)

    # Prefix command fallback: !sync
    @commands.command(name="sync")
    @commands.has_permissions(administrator=True)
    async def prefix_sync(self, ctx):
        """Forces immediate slash command sync to this server"""
        msg = await ctx.send("⏳ Syncing slash commands directly to this server...")
        try:
            self.bot.tree.copy_global_to(guild=ctx.guild)
            synced = await self.bot.tree.sync(guild=ctx.guild)
            await msg.edit(content=f"✅ Synced {len(synced)} slash commands directly to **{ctx.guild.name}**! They will now show up immediately.")
        except Exception as e:
            await msg.edit(content=f"❌ Sync failed: {e}")

    # ==========================================
    # USER SLASH COMMANDS
    # ==========================================

    @app_commands.command(name="redeem", description="Redeem your access key to receive your role")
    @app_commands.describe(key="Your access key (e.g. KH-XXXX-XXXX-XXXX)")
    async def redeem(self, interaction: discord.Interaction, key: str):
        await interaction.response.defer(ephemeral=True)
        clean_key = key.strip().upper()
        user = interaction.user
        guild = interaction.guild

        if not guild:
            await interaction.followup.send("⚠️ This command can only be used in a server.", ephemeral=True)
            return

        setting_role_id = await db.get_setting("role_id", str(self.bot.default_role_id or DISCORD_ROLE_ID or ""))
        key_record = await db.get_key(clean_key)
        target_role_id = int(key_record["role_id"]) if key_record and key_record.get("role_id") and key_record["role_id"].isdigit() else (int(setting_role_id) if setting_role_id.isdigit() else 0)

        if not target_role_id:
            await interaction.followup.send("❌ Error: Target role is not configured! Please select a role on the Web Dashboard (/admin).", ephemeral=True)
            return

        role = guild.get_role(target_role_id)
        if not role:
            await interaction.followup.send(f"❌ Error: Target role `{target_role_id}` not found on this server. Please select a valid role on the Web Dashboard.", ephemeral=True)
            return


        result = await db.redeem_key(
            key_string=clean_key,
            user_id=str(user.id),
            username=str(user),
            guild_id=str(guild.id),
            role_id=str(target_role_id)
        )

        if not result["success"]:
            embed = discord.Embed(title="❌ Redemption Failed", description=f"**{result['error']}**", color=discord.Color.red())
            embed.add_field(name="🔑 Key Entered", value=f"`{clean_key}`", inline=False)
            embed.add_field(name="Get Key", value=f"[Click here to generate a fresh 1-hour key]({BASE_URL})", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        added = await self.bot.add_role_to_user(guild.id, user.id, target_role_id, reason=f"Redeemed {clean_key}")
        if not added:
            await interaction.followup.send("⚠️ Key redeemed in database, but the bot could not assign the role. Please check role hierarchy.", ephemeral=True)
            return

        expires_at = result["expires_at"]
        duration_hours = round(result["duration_seconds"] / 3600, 1)

        embed = discord.Embed(
            title="🎉 Key Successfully Redeemed!",
            description=f"Welcome <@{user.id}>! Your access has been activated.",
            color=discord.Color.green()
        )
        embed.add_field(name="🔑 Key", value=f"`{clean_key}`", inline=True)
        embed.add_field(name="🎭 Role", value=role.mention, inline=True)
        embed.add_field(name="⏳ Duration", value=f"`{duration_hours} Hour(s)`", inline=True)
        embed.add_field(name="⏰ Expiration", value=f"<t:{expires_at}:F> (<t:{expires_at}:R>)", inline=False)
        embed.set_footer(text="Auto-revocation will remove your role when the key runs out.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="status", description="Check your active key status and remaining time")
    async def status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        active_key = await db.get_active_key_by_user(str(interaction.user.id))

        if not active_key:
            embed = discord.Embed(
                title="🔍 No Active Key Found",
                description="You do not currently have an active access key.",
                color=discord.Color.orange()
            )
            embed.add_field(name="Need a Key?", value=f"[Click here to generate a free 1-hour key]({BASE_URL})")
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        expires_at = active_key["expires_at"]
        role_mention = f"<@&{active_key['role_id']}>" if active_key.get("role_id") else "Access Role"

        embed = discord.Embed(title="🛡️ Your Active Key Status", color=discord.Color.blue())
        embed.add_field(name="🔑 Key", value=f"`{active_key['key_string']}`", inline=True)
        embed.add_field(name="🎭 Role", value=role_mention, inline=True)
        embed.add_field(name="⏳ Time Remaining", value=f"<t:{expires_at}:R>\n(Expires <t:{expires_at}:F>)", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="getkey", description="Get the website link to generate a free key via LootLabs")
    async def getkey(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="🔑 Generate Your Free Access Key",
            description="Complete a short LootLabs task to unlock an instant **1-Hour Access Key**!",
            color=discord.Color.purple()
        )
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Get Key via LootLabs", style=discord.ButtonStyle.link, url=BASE_URL, emoji="🚀"))
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    # ==========================================
    # ADMIN SLASH COMMANDS
    # ==========================================

    @app_commands.command(name="admin_createkey", description="[Admin] Generate custom keys directly from Discord")
    async def admin_createkey(self, interaction: discord.Interaction, duration_hours: float = 1.0, custom_key: str = None, notes: str = None):
        if not self.is_admin(interaction):
            await interaction.response.send_message("⛔ Administrator permission required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        k = await db.create_key(
            duration_seconds=int(duration_hours * 3600),
            created_by=f"admin_discord_{interaction.user.id}",
            notes=notes or f"Generated by {interaction.user}",
            custom_key=custom_key
        )
        embed = discord.Embed(title="✅ Custom Key Created", color=discord.Color.green())
        embed.add_field(name="🔑 Key", value=f"`{k['key_string']}`", inline=False)
        embed.add_field(name="⏳ Duration", value=f"`{duration_hours} Hours`", inline=True)
        embed.add_field(name="📝 Note", value=notes or "None", inline=True)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="admin_revoke", description="[Admin] Revoke an active key and remove role immediately")
    async def admin_revoke(self, interaction: discord.Interaction, key: str):
        if not self.is_admin(interaction):
            await interaction.response.send_message("⛔ Administrator permission required.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        clean_key = key.strip().upper()
        k = await db.get_key(clean_key)
        if not k:
            await interaction.followup.send("❌ Key does not exist.", ephemeral=True)
            return

        if k.get("redeemed_by_user_id"):
            uid = int(k["redeemed_by_user_id"])
            gid = int(k.get("guild_id") or self.bot.default_guild_id)
            rid = int(k.get("role_id") or self.bot.default_role_id)
            await self.bot.remove_role_from_user(gid, uid, rid, reason=f"Revoked by {interaction.user}")

        await db.revoke_key(clean_key, reason=f"Revoked via Discord by {interaction.user}")
        embed = discord.Embed(title="🛑 Key Revoked", description=f"Key `{clean_key}` revoked and role removed.", color=discord.Color.red())
        await interaction.followup.send(embed=embed, ephemeral=True)
