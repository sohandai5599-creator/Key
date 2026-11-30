# 🔑 KeyHub — Discord Bot & LootLabs Web Key System

An automated key generation and role management platform inspired by **[KeyHub.cc](https://keyhub.cc/dashboard/)**.

Users generate a **1-Hour Access Key** on the web by completing a **LootLabs checkpoint**. When redeemed inside Discord via `/redeem`, the bot grants the designated role for the key's duration. Once the key expires, the bot **automatically removes the role** and notifies the user via DM!

---

## Deploying the website to Vercel

The Vercel project must include `api/`, `web/`, `database/`, `config.py`,
`requirements.txt`, and `vercel.json`. The Python entrypoint is `api/index.py`;
all requests, including static assets, are served by FastAPI.

Set `ADMIN_PASSWORD` to a unique password and `SECRET_KEY` to a long random
value in Vercel's project environment variables before enabling the admin
dashboard. Admin login stays disabled when `ADMIN_PASSWORD` is unset on
Vercel. Set `DISCORD_INVITE_URL` and the LootLabs settings as needed. `BASE_URL`
defaults to the Vercel production domain; set it explicitly for a custom domain.
Redeploy after changing environment variables. Local `.env` files and database
records are excluded from deployment.

**Hosting limits:** this version stores SQLite data in Vercel's temporary
filesystem. Keys, sessions, and settings are not durable and are not shared
between function instances or with a separately hosted bot. Use a shared,
persistent database before using this deployment for real access keys.
Vercel hosts only the web app; the Discord bot and its expiry worker require
an always-running host.

In `/admin`, click **Edit Panel** beside the panel preview to change the script
name, header, title, and footer. Click **Save Panel** to apply the edit. The
default branding is **Spray Key**. The panel contains Redeem Key, Reset HWID,
and Key Info; it no longer distributes a loadstring. Newly posted Discord
panels use the saved text when the bot shares this database. Existing Discord
messages must be updated or reposted using the updated bot.

Discord redemption checks role permissions before activation and leaves an
unused key unchanged if role delivery fails. The same user can retry an active
key in its original server to restore a missing role, with its original expiry.
Another user or server cannot reuse it. Simultaneous requests are serialized
so one key cannot activate access for two people.

---

## ✨ Features

- **🌐 KeyHub Modern Cyberpunk UI**: Sleek dark aesthetic with glowing accents, animated progress bars, live stats, and mobile responsiveness.
- **🛡️ LootLabs Gateway Integration**:
  - Browser session tracking for the LootLabs return trip.
  - Redirects users through your LootLabs link to monetize traffic.
  - Generates a unique 1-Hour key (e.g. `KH-7A9B-4D1C-8E2F`) immediately upon completion.
  - Built-in **Demo/Test Simulator** mode so you can test the full flow on `localhost` without needing ads!
- **🤖 Automated Discord Bot**:
  - Slash command `/redeem key:<YOUR_KEY>` grants the role instantly.
  - Dynamic Discord relative countdowns (`<t:timestamp:R>`).
  - **Auto-Revocation Engine**: A 30-second background worker checks the database and automatically strips the Discord role as soon as the key runs out.
  - **Key Stacking / Extension**: Redeeming another key adds to remaining time.
  - `/status` to view active key and remaining time.
  - `/getkey` sends a direct button to the web generator.
- **📊 Admin Portal (`/admin`)**:
  - Password protected master dashboard.
  - Live analytics cards: Total Keys, Unused, Active Users, Expired, Redeemed Today.
  - Bulk & custom key generator (1h, 12h, 24h, 7d, 30d, permanent).
  - Search & filter keys by status.
  - Instant Revoke button (strips the role in Discord in real-time).
- **🔍 Key Checker (`/check`)**:
  - Public lookup page to check if any key is unused, active, or expired.
- **⚡ Zero Configuration Database**:
  - Powered by async SQLite (`aiosqlite`) — no external SQL server required.

---

## 📁 Project Structure

```
d:\key\
├── .env                  # Configuration variables
├── .env.example          # Example environment settings
├── config.py             # Central configuration loader
├── main.py               # Unified runner (starts Web + Discord bot)
├── run.bat               # Easy 1-click Windows starter
├── requirements.txt      # Python dependencies
├── test_system.py        # Automated test suite
├── database/
│   ├── __init__.py
│   └── db.py             # SQLite async queries and schema
├── web/
│   ├── __init__.py
│   ├── app.py            # FastAPI server & routes
│   ├── static/           # CSS styling & icons
│   └── templates/        # Cyberpunk Jinja2 HTML templates
└── bot/
    ├── __init__.py
    ├── client.py         # Discord bot client & auto-revocation worker
    └── cogs/
        └── key_system.py # Slash commands (/redeem, /status, /getkey, /admin)
```

---

## 🚀 Quick Start Guide

### 1. Requirements
- Python 3.10+ (Python 3.12 is recommended)
- A Discord Bot Application

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure `.env`
Open `.env` in any text editor and fill in your values:

```env
# Discord Bot Token (from Discord Developer Portal)
DISCORD_BOT_TOKEN=YOUR_BOT_TOKEN_HERE

# Your Discord Server ID
DISCORD_GUILD_ID=123456789012345678

# The Role ID given to users upon key redemption
DISCORD_ROLE_ID=123456789012345678

# (Optional) Log channel for redemption & expiry announcements
DISCORD_LOG_CHANNEL_ID=

# Your Discord invite link displayed on the web
DISCORD_INVITE_URL=https://discord.gg/pWXwJjW2eT

# Admin Dashboard Password (at /admin)
ADMIN_PASSWORD=admin123

# Default key duration in hours
DEFAULT_KEY_DURATION_HOURS=1

# LootLabs Settings:
# Set to true to test locally without ads; set to false when using your real LootLabs link
LOOTLABS_TEST_MODE=true
LOOTLABS_LINK_URL=https://loot-link.com/s?YOUR_LINK_ID
```

---

## 🤖 Setting Up the Discord Bot

1. Go to the **[Discord Developer Portal](https://discord.com/developers/applications)**.
2. Click **New Application** and give it a name (e.g. `KeyHub Bot`).
3. Go to the **Bot** tab:
   - Click **Reset Token** and copy your token into `DISCORD_BOT_TOKEN` in `.env`.
   - Scroll down to **Privileged Gateway Intents** and **ENABLE**:
     - ✅ **Server Members Intent** *(Mandatory for assigning and revoking roles!)*
     - ✅ **Message Content Intent**
4. Invite the bot to your server:
   - Go to **OAuth2** -> **URL Generator**.
   - Select scopes: `bot`, `applications.commands`.
   - Select bot permissions: `Manage Roles`, `Send Messages`, `Embed Links`, `Read Messages/View Channels`.
   - Copy the generated URL into your browser to invite the bot.
5. **⚠️ CRUCIAL ROLE HIERARCHY STEP**:
   - In Discord, go to **Server Settings** -> **Roles**.
   - Drag the **Bot's role** to be **ABOVE** the role it will give to users. (Discord does not permit bots to assign roles higher than their own highest role).
6. Enable **Developer Mode** in Discord (`User Settings` -> `Advanced` -> `Developer Mode`).
   - Right-click your server -> **Copy Server ID** -> paste into `DISCORD_GUILD_ID`.
   - Right-click the role you want to grant -> **Copy Role ID** -> paste into `DISCORD_ROLE_ID`.

---

## 💰 Connecting LootLabs (Live Monetization)

When you are ready to earn from your LootLabs links:

1. In your **LootLabs Dashboard**, create a new link.
2. In the link settings, set the **Destination URL** to:
   ```
   https://key-mu-liart.vercel.app/lootlab-callback
   ```
3. The configured LootLabs link is `https://loot-link.com/s?ZotyY8T2`.
4. Update your `.env`:
   ```env
   LOOTLABS_TEST_MODE=false
   LOOTLABS_LINK_URL=https://loot-link.com/s?ZotyY8T2
   ```
5. When users click **Start LootLabs & Get Key**, they will be directed through LootLabs, and when completed, redirected straight to their generated 1-hour key!

The website opens the fixed LootLabs link directly and sets a 30-minute,
HTTP-only browser cookie. After completion, LootLabs must redirect to the
destination above in the same browser. The return handler restores the session
from that cookie and displays the generated key. No `callback=` parameter is
appended: LootLabs requires its destination to be configured in the publisher
dashboard. This fixed destination flow does not independently prove task
completion; authenticated provider postbacks or the encrypted Redirect API
are needed for stronger completion verification. Temporary SQLite storage on
Vercel can also lose sessions; use shared persistent storage for production.

---

## ▶️ Running the Application

### Windows (1-Click):
Double-click `run.bat` or run:
```bash
python main.py
```

### Linux / Mac / VPS:
```bash
python3 main.py
```

The unified runner starts:
- 🌐 **Web Gateway**: [http://localhost:8080](http://localhost:8080)
- ⚙️ **Admin Portal**: [http://localhost:8080/admin](http://localhost:8080/admin) *(Password: `admin123`)*
- 🤖 **Discord Bot**: Connected & listening for `/redeem` slash commands!

---

## 🎮 Command Reference

### Discord Slash Commands

| Command | Permissions | Description |
|---|---|---|
| `/redeem key:<KEY>` | Everyone | Redeems a key, grants role for 1 hour, sets auto-expiry timer. |
| `/status` | Everyone | Displays active key, role name, and countdown `<t:timestamp:R>`. |
| `/getkey` | Everyone | Sends link & button to the LootLabs web generator. |
| `/keyhub_help` | Everyone | Displays guide on how the key system works. |
| `/admin_createkey` | Admin | Generates custom keys with custom durations & notes. |
| `/admin_revoke` | Admin | Instantly revokes a key and strips the role from the user. |
| `/admin_stats` | Admin | Displays real-time keys, active roles, and redemption stats. |

### Web Endpoints

| URL | Description |
|---|---|
| `/` | KeyHub Gateway landing page with live stats and "Get Key" CTA |
| `/getkey` | Creates unique verification session and opens LootLabs gateway |
| `/lootlab-gateway` | Checkpoint screen (with real LootLabs redirect or instant demo timer) |
| `/lootlab-callback` | Validates session, generates 1-hour key, sends to claim page |
| `/claim?key=...` | Displays the key, 1-click copy, and Discord redeem instructions |
| `/check?key=...` | Public key checker to check validity and expiration |
| `/admin` | Master management portal (stats, key table, bulk generator, revoke) |

---

## 🧪 Running the Automated Test Suite

A comprehensive end-to-end test suite is included in `test_system.py`:
```bash
python test_system.py
```
This tests all 12 core components:
1. Home page rendering
2. Session initialization
3. LootLabs gateway screen
4. Callback & key generation
5. Claim page rendering
6. Key validity checker
7. Discord redemption logic & expiration calculation
8. Double-redemption prevention
9. Active key lookup
10. Admin authentication & custom bulk generation
11. Background role revocation engine
12. Database integrity checks

---

## 📜 License
MIT License — Feel free to use, modify, and deploy for your Discord communities and gaming projects!
