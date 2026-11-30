import os
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

from fastapi import FastAPI, Request, Form, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from config import (
    BASE_DIR,
    BASE_URL,
    WEB_HOST,
    WEB_PORT,
    ADMIN_PASSWORD,
    SECRET_KEY,
    DEFAULT_KEY_DURATION_HOURS,
    DEFAULT_KEY_DURATION_SECONDS,
    LOOTLABS_LINK_URL,
    LOOTLABS_TEST_MODE,
    DISCORD_INVITE_URL,
    DISCORD_GUILD_ID,
    DISCORD_ROLE_ID,
)
from database.db import db

app = FastAPI(title="KeyHub Access System")

@app.on_event("startup")
async def on_startup():
    """Ensure database schema is initialized on any platform (VPS, Local, Vercel)"""
    try:
        await db.init_db()
    except Exception as e:
        print(f"[KeyHub] Database init on startup warning: {e}")

# Session middleware for admin authentication

app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, session_cookie="keyhub_session", max_age=86400)

# Static and Templates
STATIC_DIR = BASE_DIR / "web" / "static"
TEMPLATES_DIR = BASE_DIR / "web" / "templates"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


# Format timestamp helper
def format_timestamp(ts: Optional[int]) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def render_template(request: Request, name: str, context: Optional[Dict[str, Any]] = None, status_code: int = 200) -> HTMLResponse:
    ctx = context.copy() if context else {}
    return templates.TemplateResponse(request=request, name=name, context=ctx, status_code=status_code)


# Reference to the Discord bot client (injected when running united in main.py)
discord_bot = None

def set_bot_instance(bot):
    global discord_bot
    discord_bot = bot


# ==========================================
# PUBLIC ROUTES
# ==========================================

LOOTLABS_COOKIE = "keyhub_lootlabs"
LOOTLABS_SESSION_MAX_AGE = 1800


def redirect_to_lootlabs(request: Request, session_id: str):
    # A fixed destination in LootLabs returns to /lootlab-callback. Remember
    # which visitor started the checkpoint without inventing a callback parameter.
    response = RedirectResponse(url=LOOTLABS_LINK_URL, status_code=303)
    response.set_cookie(
        LOOTLABS_COOKIE,
        session_id,
        max_age=LOOTLABS_SESSION_MAX_AGE,
        path="/lootlab-callback",
        httponly=True,
        secure=bool(os.getenv("VERCEL")) or request.url.scheme == "https",
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

@app.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    """Home landing page with server statistics and key generation CTA"""
    stats = await db.get_system_stats()
    return render_template(
        request,
        "index.html",
        {
            "stats": stats,
            "duration_hours": DEFAULT_KEY_DURATION_HOURS,
            "invite_url": DISCORD_INVITE_URL,
        }
    )



@app.get("/getkey")
async def start_get_key(request: Request):
    """Remember the visitor, then open the configured LootLabs checkpoint."""
    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")
    session_id = await db.create_lootlabs_session(client_ip, user_agent)
    if not LOOTLABS_TEST_MODE:
        if not LOOTLABS_LINK_URL:
            raise HTTPException(status_code=503, detail="The checkpoint is temporarily unavailable. Please try again later.")
        return redirect_to_lootlabs(request, session_id)
    return RedirectResponse(url=f"/lootlab-gateway?session={session_id}", status_code=303)


@app.get("/lootlab-gateway", response_class=HTMLResponse)
async def lootlab_gateway_page(request: Request, session: Optional[str] = None):
    """Renders the LootLabs checkpoint screen or performs external redirect"""
    if not session:
        return RedirectResponse(url="/getkey")

    session_record = await db.get_lootlabs_session(session)
    if not session_record:
        return RedirectResponse(url="/getkey")

    # If session already claimed, send straight to claim page
    if session_record["status"] == "completed" and session_record["claimed_key"]:
        return RedirectResponse(url=f"/claim?key={session_record['claimed_key']}")

    if not LOOTLABS_TEST_MODE:
        if not LOOTLABS_LINK_URL:
            raise HTTPException(status_code=503, detail="The checkpoint is temporarily unavailable. Please try again later.")
        return redirect_to_lootlabs(request, session)

    return render_template(
        request,
        "lootlab.html",
        {
            "session_id": session,
            "is_real_lootlabs": False,
            "lootlab_url": "",
            "duration_hours": DEFAULT_KEY_DURATION_HOURS,
            "invite_url": DISCORD_INVITE_URL,
        }
    )


@app.post("/lootlab-callback")
@app.get("/lootlab-callback")
async def lootlab_callback(request: Request, session_id: Optional[str] = Form(None), session: Optional[str] = None):
    """
    Landing destination configured in the publisher's LootLabs dashboard.
    The browser cookie restores the visitor's session on the return trip.
    This fixed destination flow does not independently verify task completion.
    """
    sid = request.cookies.get(LOOTLABS_COOKIE)
    if LOOTLABS_TEST_MODE:
        sid = sid or session_id or session or request.query_params.get("session_id")
    if not sid:
        raise HTTPException(status_code=400, detail="Start Get Key on this website, then complete LootLabs in the same browser.")

    session_record = await db.get_lootlabs_session(sid)
    if not session_record:
        raise HTTPException(status_code=400, detail="Your checkpoint session expired. Please return home and start Get Key again.")

    if time.time() - session_record["created_at"] > LOOTLABS_SESSION_MAX_AGE:
        raise HTTPException(status_code=400, detail="Your checkpoint session expired. Please return home and start Get Key again.")

    # If already completed, just send to claim
    if session_record["claimed_key"]:
        return RedirectResponse(url=f"/claim?key={session_record['claimed_key']}", status_code=303)

    # Generate a fresh 1-hour key
    new_key = await db.create_key(
        duration_seconds=DEFAULT_KEY_DURATION_SECONDS,
        created_by="lootlabs_web",
        notes=f"LootLabs Session: {sid[:12]}"
    )

    # Mark session completed
    await db.complete_lootlabs_session(sid, new_key["key_string"])

    return RedirectResponse(url=f"/claim?key={new_key['key_string']}", status_code=303)


@app.get("/claim", response_class=HTMLResponse)
async def claim_page(request: Request, key: Optional[str] = None):
    """Displays the generated key with 1-click copy & Discord instructions"""
    if not key:
        return RedirectResponse(url="/getkey")

    key_record = await db.get_key(key)
    if not key_record:
        return RedirectResponse(url="/getkey")

    return render_template(
        request,
        "claim.html",
        {
            "key": key_record,
            "invite_url": DISCORD_INVITE_URL,
        }
    )


@app.get("/check", response_class=HTMLResponse)
async def check_key_page(request: Request, key: Optional[str] = None):
    """Allows checking the validity, expiration and status of any key"""
    key_info = None
    if key:
        k = await db.get_key(key)
        if k:
            key_info = dict(k)
            key_info["created_at_fmt"] = format_timestamp(k.get("created_at"))
            key_info["redeemed_at_fmt"] = format_timestamp(k.get("redeemed_at"))
            key_info["expires_at_fmt"] = format_timestamp(k.get("expires_at"))

    return render_template(
        request,
        "check.html",
        {
            "search_key": key,
            "key_info": key_info,
            "invite_url": DISCORD_INVITE_URL,
        }
    )


# ==========================================
# API ENDPOINTS
# ==========================================

@app.get("/api/stats")
async def api_stats():
    """Returns current key stats in JSON format"""
    return await db.get_system_stats()


@app.get("/api/key/{key_string}")
async def api_get_key(key_string: str):
    """Returns key info in JSON format"""
    k = await db.get_key(key_string)
    if not k:
        raise HTTPException(status_code=404, detail="Key not found")
    return k


@app.post("/api/redeem")
async def api_redeem(
    key_string: str = Form(...),
    user_id: str = Form(...),
    username: str = Form(...),
    guild_id: str = Form(...),
    role_id: str = Form(...)
):
    """Programmatic API to redeem a key (used by bots / integrations)"""
    res = await db.redeem_key(
        key_string=key_string,
        user_id=user_id,
        username=username,
        guild_id=guild_id,
        role_id=role_id
    )
    return res


# ==========================================
# ADMIN PORTAL
# ==========================================

def is_admin(request: Request) -> bool:
    return request.session.get("is_admin") is True


@app.get("/admin", response_class=HTMLResponse)
async def admin_portal(
    request: Request,
    status: str = "all",
    search: Optional[str] = None,
    msg: Optional[str] = None
):
    """Admin dashboard with key management and statistics"""
    if not is_admin(request):
        return render_template(request, "admin_login.html", {"invite_url": DISCORD_INVITE_URL})

    stats = await db.get_system_stats()
    result = await db.get_all_keys(limit=100, offset=0, status=status, search=search)
    panel_settings = await db.get_all_settings()
    active_role_id = await db.get_setting("role_id", str(DISCORD_ROLE_ID))
    available_roles = discord_bot.get_available_roles() if discord_bot and discord_bot.is_ready() else []

    # Format timestamps for display
    formatted_keys = []
    for k in result["keys"]:
        item = dict(k)
        item["created_at_fmt"] = format_timestamp(k.get("created_at"))
        item["redeemed_at_fmt"] = format_timestamp(k.get("redeemed_at"))
        item["expires_at_fmt"] = format_timestamp(k.get("expires_at"))
        formatted_keys.append(item)

    config_info = {
        "guild_id": DISCORD_GUILD_ID,
        "role_id": active_role_id,
        "lootlabs_link": LOOTLABS_LINK_URL,
        "lootlabs_test_mode": LOOTLABS_TEST_MODE,
        "bot_online": bool(discord_bot and not discord_bot.is_closed() and discord_bot.is_ready()),
    }

    return render_template(
        request,
        "admin_dashboard.html",
        {
            "stats": stats,
            "keys": formatted_keys,
            "current_status": status,
            "search": search,
            "msg": msg,
            "config_info": config_info,
            "panel_settings": panel_settings,
            "active_role_id": active_role_id,
            "available_roles": available_roles,
            "invite_url": DISCORD_INVITE_URL,
        }
    )




@app.post("/admin/login")
async def admin_login(request: Request, password: str = Form(...)):
    if ADMIN_PASSWORD and secrets.compare_digest(password, ADMIN_PASSWORD):
        request.session["is_admin"] = True
        return RedirectResponse(url="/admin", status_code=303)
    return render_template(
        request,
        "admin_login.html",
        {
            "error": "Invalid administrator password. Check your ADMIN_PASSWORD in .env",
            "invite_url": DISCORD_INVITE_URL,
        }
    )


@app.get("/admin/logout")
async def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/admin", status_code=303)


@app.post("/admin/generate-key")
async def admin_generate_key(
    request: Request,
    duration_hours: float = Form(1.0),
    quantity: int = Form(1),
    custom_key: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    role_id: Optional[str] = Form(None)
):
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    duration_seconds = int(duration_hours * 3600)
    qty = max(1, min(50, quantity))
    created_count = 0
    assigned_role = role_id.strip() if role_id and role_id.strip() else None

    if custom_key and custom_key.strip():
        try:
            await db.create_key(
                duration_seconds=duration_seconds,
                created_by="admin_custom",
                notes=notes or "Admin Custom Key",
                custom_key=custom_key.strip(),
                role_id=assigned_role
            )
            created_count += 1
        except Exception as e:
            return RedirectResponse(url=f"/admin?msg=Error+creating+key:+{str(e)}", status_code=303)
    else:
        for _ in range(qty):
            await db.create_key(
                duration_seconds=duration_seconds,
                created_by="admin_bulk" if qty > 1 else "admin",
                notes=notes or f"Generated by Admin ({duration_hours}h)",
                role_id=assigned_role
            )
            created_count += 1

    return RedirectResponse(
        url=f"/admin?msg=Successfully+generated+{created_count}+key(s)+with+{duration_hours}h+duration!",
        status_code=303
    )


@app.post("/admin/update-role")
async def admin_update_role(request: Request, role_id: str = Form(...)):
    """Update the default role given to redeemed users directly from web"""
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    clean_rid = role_id.strip()
    await db.set_setting("role_id", clean_rid)

    if discord_bot and clean_rid.isdigit():
        discord_bot.default_role_id = int(clean_rid)

    return RedirectResponse(url=f"/admin?msg=Target+role+updated+to+{clean_rid}!", status_code=303)



@app.post("/admin/revoke")
async def admin_revoke_key(request: Request, key_string: str = Form(...)):
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    key = await db.get_key(key_string)
    if key and key.get("redeemed_by_user_id") and discord_bot:
        # Trigger immediate role removal through discord bot
        try:
            await discord_bot.remove_role_from_user(
                guild_id=key.get("guild_id") or DISCORD_GUILD_ID,
                user_id=key.get("redeemed_by_user_id"),
                role_id=key.get("role_id") or DISCORD_ROLE_ID,
                reason="Admin manual revocation"
            )
        except Exception as e:
            print(f"[Admin] Warning: Could not remove Discord role: {e}")

    await db.revoke_key(key_string, reason="Revoked via Admin Dashboard")
    return RedirectResponse(url=f"/admin?msg=Key+{key_string}+has+been+revoked!", status_code=303)


@app.post("/admin/delete")
async def admin_delete_key(request: Request, key_id: int = Form(...)):
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    await db.delete_key(key_id)
    return RedirectResponse(url="/admin?msg=Key+record+deleted+successfully", status_code=303)


@app.post("/admin/settings")
async def admin_update_settings(
    request: Request,
    script_name: str = Form(..., max_length=256),
    panel_title: str = Form(..., max_length=256),
    panel_header: str = Form(..., max_length=256),
    panel_footer: str = Form(..., max_length=2048)
):
    """Save dynamic panel and script settings from the web dashboard"""
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    settings = {
        "script_name": script_name.strip(),
        "panel_title": panel_title.strip(),
        "panel_header": panel_header.strip(),
        "panel_footer": panel_footer.strip(),
    }
    if not all(settings.values()):
        raise HTTPException(status_code=422, detail="Panel text cannot be blank.")
    await db.set_settings(settings)

    return RedirectResponse(url="/admin?msg=Panel+and+script+settings+updated+successfully!", status_code=303)


@app.post("/admin/send-panel")
async def admin_send_panel(request: Request, channel_id: str = Form(...)):
    """Remotely deploys the interactive Discord panel from the web dashboard"""
    if not is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)

    if not discord_bot or discord_bot.is_closed():
        return RedirectResponse(url="/admin?msg=Error:+Discord+bot+is+offline+or+not+connected.", status_code=303)

    clean_cid = channel_id.strip()
    if not clean_cid.isdigit():
        return RedirectResponse(url="/admin?msg=Error:+Invalid+channel+ID.+Must+be+numbers+only.", status_code=303)

    res = await discord_bot.send_panel_to_channel(int(clean_cid))
    if res["success"]:
        return RedirectResponse(
            url=f"/admin?msg=Panel+successfully+sent+to+Discord+channel+#{res.get('channel_name','channel')}!",
            status_code=303
        )
    else:
        return RedirectResponse(
            url=f"/admin?msg=Failed+to+send+panel:+{res.get('error')}",
            status_code=303
        )

