import asyncio
import os
import discord
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
token = os.getenv("DISCORD_BOT_TOKEN")

client = discord.Client(intents=discord.Intents.default())

@client.event
async def on_ready():
    for g in client.guilds:
        print(f"=== Server: {g.name} (ID: {g.id}) ===")
        print("Text Channels:")
        for c in g.text_channels:
            print(f"  #{c.name} -> ID: {c.id}")
        print("\nAvailable Roles:")
        for r in g.roles:
            if not r.is_default():
                print(f"  • {r.name} -> ID: {r.id}")
    await client.close()

if __name__ == "__main__":
    asyncio.run(client.start(token))
