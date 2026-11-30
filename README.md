# 🌐 KeyHub Web Gateway — Vercel Deployment Guide

This package contains the standalone web application for **KeyHub & LootLabs**, pre-configured for **[Vercel](https://vercel.com)** serverless deployment.

---

## 🚀 How to Deploy on Vercel

### Method 1: Using GitHub (Recommended)
1. Push this folder to a GitHub repository (e.g. `keyhub-web`).
2. Go to **[vercel.com](https://vercel.com)** and log in.
3. Click **Add New** -> **Project**.
4. Import your GitHub repository.
5. In the **Environment Variables** section, add:
   - `ADMIN_PASSWORD` = `admin123` (or your chosen admin password)
   - `SECRET_KEY` = `your-random-secret-key-9988`
   - `LOOTLABS_LINK_URL` = `https://lootdest.org/s?RlVpREPM`
   - `LOOTLABS_TEST_MODE` = `false`
   - `DEFAULT_KEY_DURATION_HOURS` = `1`
   - `DISCORD_GUILD_ID` = `1561870320183541845`
   - `DISCORD_ROLE_ID` = `1572709059511976029`
   - `DISCORD_INVITE_URL` = `https://discord.gg/yourserver`
6. Click **Deploy**!
7. Vercel will give you a public URL like:
   `https://your-project.vercel.app`

---

### Method 2: Using Vercel CLI
Run the following in this folder:
```bash
npm install -g vercel
vercel
```
Follow the prompts to link and deploy your project!

---

## 🔗 LootLabs Configuration
In your **LootLabs Dashboard**, set the destination URL to:
```
https://YOUR-PROJECT.vercel.app/lootlab-callback?session={SESSION_ID}
```
Users will visit your site, complete LootLabs, and be automatically redirected back to receive their generated 1-hour key!
