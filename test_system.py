import asyncio
import time
from starlette.testclient import TestClient
from database.db import db
from web.app import app
from config import ADMIN_PASSWORD, DEFAULT_KEY_DURATION_SECONDS


async def run_tests():
    print("--- [1] INITIALIZING DATABASE ---")
    await db.init_db()

    client = TestClient(app)

    print("\n--- [2] TESTING HOME PAGE (/) ---")
    res = client.get("/")
    assert res.status_code == 200, f"Expected 200, got {res.status_code}"
    assert "KeyHub" in res.text
    assert "Start LootLabs" in res.text
    print("✓ Home page loaded successfully.")

    print("\n--- [3] TESTING GET KEY INITIATION (/getkey) ---")
    res = client.get("/getkey", follow_redirects=False)
    assert res.status_code == 303, f"Expected 303 redirect, got {res.status_code}"
    redirect_url = res.headers["location"]
    assert "/lootlab-gateway?session=" in redirect_url
    session_id = redirect_url.split("session=")[-1]
    print(f"✓ Session initiated: {session_id}")

    print("\n--- [4] TESTING LOOTLABS GATEWAY PAGE ---")
    res = client.get(f"/lootlab-gateway?session={session_id}")
    assert res.status_code == 200
    assert "LootLabs Verification Portal" in res.text
    print("✓ LootLabs gateway page rendered properly.")

    print("\n--- [5] TESTING LOOTLABS COMPLETION & KEY GENERATION ---")
    res = client.post("/lootlab-callback", data={"session_id": session_id}, follow_redirects=False)
    assert res.status_code == 303
    claim_url = res.headers["location"]
    assert "/claim?key=" in claim_url
    generated_key = claim_url.split("key=")[-1]
    print(f"✓ Key successfully generated via LootLabs callback: {generated_key}")

    print("\n--- [6] TESTING CLAIM PAGE (/claim) ---")
    res = client.get(f"/claim?key={generated_key}")
    assert res.status_code == 200
    assert generated_key in res.text
    assert "/redeem" in res.text
    print("✓ Claim page rendered with generated key and Discord instructions.")

    print("\n--- [7] TESTING KEY CHECKER (/check) - UNUSED STATUS ---")
    res = client.get(f"/check?key={generated_key}")
    assert res.status_code == 200
    assert "Unused (Ready to Redeem)" in res.text
    print("✓ Key Checker correctly shows status as 'Unused'.")

    print("\n--- [8] TESTING DISCORD REDEMPTION ENGINE ---")
    fake_user_id = "987654321098765432"
    fake_username = "RobloxGamer#1337"
    fake_guild_id = "112233445566778899"
    fake_role_id = "998877665544332211"

    redeem_res = await db.redeem_key(
        key_string=generated_key,
        user_id=fake_user_id,
        username=fake_username,
        guild_id=fake_guild_id,
        role_id=fake_role_id
    )
    assert redeem_res["success"] is True, f"Redeem failed: {redeem_res}"
    assert redeem_res["key"]["status"] == "active"
    assert redeem_res["expires_at"] == redeem_res["key"]["redeemed_at"] + DEFAULT_KEY_DURATION_SECONDS
    print(f"✓ Key redeemed! Status is active. Expires in {DEFAULT_KEY_DURATION_SECONDS}s at timestamp {redeem_res['expires_at']}.")

    print("\n--- [9] TESTING DOUBLE-REDEMPTION PROTECTION ---")
    double_res = await db.redeem_key(
        key_string=generated_key,
        user_id="another_user",
        username="AnotherUser#0002",
        guild_id=fake_guild_id,
        role_id=fake_role_id
    )
    assert double_res["success"] is False
    assert "already been redeemed" in double_res["error"]
    print("✓ Double redemption prevented cleanly.")

    print("\n--- [10] TESTING ACTIVE KEY CHECK IN /check ---")
    res = client.get(f"/check?key={generated_key}")
    assert res.status_code == 200
    assert "Currently Active" in res.text
    assert fake_username in res.text
    print("✓ Key Checker reflects 'Currently Active' with redeemed user.")

    print("\n--- [11] TESTING ADMIN PORTAL AUTHENTICATION & DASHBOARD ---")
    # Login
    login_res = client.post("/admin/login", data={"password": ADMIN_PASSWORD}, follow_redirects=True)
    assert login_res.status_code == 200
    assert "Management Dashboard" in login_res.text
    assert generated_key in login_res.text
    print("✓ Admin authenticated and viewed live dashboard.")

    # Admin bulk generation
    gen_res = client.post("/admin/generate-key", data={"duration_hours": "24", "quantity": "3", "notes": "Test VIP"}, follow_redirects=True)
    assert gen_res.status_code == 200
    assert "Successfully generated 3 key(s)" in gen_res.text
    print("✓ Admin generated custom bulk keys.")

    print("\n--- [12] TESTING EXPIRATION & ROLE REVOCATION SWEEP ---")
    # Simulate a key that expired 10 seconds ago
    expired_key = await db.create_key(duration_seconds=3600, created_by="test_expiry")
    now = int(time.time())
    import aiosqlite
    async with aiosqlite.connect(db.db_path) as conn:
        await conn.execute(
            """
            UPDATE keys SET status = 'active', redeemed_at = ?, expires_at = ?, redeemed_by_user_id = '123'
            WHERE id = ?
            """,
            (now - 3700, now - 100, expired_key["id"])
        )
        await conn.commit()


    to_revoke = await db.get_expired_keys_to_revoke()
    assert any(k["id"] == expired_key["id"] for k in to_revoke), "Expired key not caught by query"
    print(f"✓ Expiration engine detected {len(to_revoke)} expired key(s) to revoke.")

    # Mark expired
    await db.mark_key_expired(expired_key["id"])
    k_after = await db.get_key_by_id(expired_key["id"])
    assert k_after["status"] == "expired"
    print("✓ Key marked as expired.")

    print("\n==========================================")
    print("🎉 ALL TESTS PASSED SUCCESSFULLY! (12/12)")
    print("==========================================")


if __name__ == "__main__":
    asyncio.run(run_tests())
