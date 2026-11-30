import asyncio
import os
import discord
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
token = os.getenv("DISCORD_BOT_TOKEN")

client = discord.Client(intents=discord.Intents.default())

@client.event
async def on_ready():
    ch_id = 1575549330952163388  # #panel channel
    channel = client.get_channel(ch_id) or await client.fetch_channel(ch_id)
    if channel:
        print(f"Found channel #{channel.name}")
        from bot.cogs.key_system import SprayKeyPanelView
        from database.db import db
        await db.init_db()
        settings = await db.get_all_settings()

        embed = discord.Embed(
            title=settings.get("panel_title", "Spray Key Panel"),
            description=f"Manage your key for **{settings.get('script_name', 'Spray Key')}** below.",
            color=discord.Color.from_rgb(88, 101, 242)
        )
        embed.set_author(name=settings.get("panel_header", "Spray Key"))
        embed.set_footer(text=settings.get("panel_footer", "Spray Key Management System"))

        class SendView(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=None)
                self.add_item(discord.ui.Button(label="Redeem Key", style=discord.ButtonStyle.primary, emoji="🔑", custom_id="panel_btn_redeem"))
                self.add_item(discord.ui.Button(label="Reset HWID", style=discord.ButtonStyle.secondary, emoji="🔄", custom_id="panel_btn_resethwid"))
                self.add_item(discord.ui.Button(label="Key Info", style=discord.ButtonStyle.secondary, emoji="ℹ️", custom_id="panel_btn_keyinfo"))

        view = SendView()
        # Try editing existing message
        try:
            old_msg = await channel.fetch_message(1576742773422559436)
            await old_msg.edit(embed=embed, view=view)
            print("✅ Existing Spray Key panel updated!")
        except Exception:
            msg = await channel.send(embed=embed, view=view)
            print(f"✅ Panel posted successfully! Message ID: {msg.id}")

    await client.close()

if __name__ == "__main__":
    asyncio.run(client.start(token))
