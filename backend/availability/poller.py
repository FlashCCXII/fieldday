"""
Keep injury statuses current from inside the web app (item 27a cadence).

Why in-app and not a GitHub Action: statuses move all day and settle shortly
before tip-off / puck drop, so they need polling every few minutes on game
days. As an Action that's ~100 short runs a day - more than the free Actions
minutes (which already ran out once, Oct 2026). Here it's one cheap request
per league on a timer, in a process that's running anyway.

    10:00-24:00 ET   every 10 minutes (pre-game windows for every sport)
    otherwise        every 60 minutes

On by default on Render (the RENDER env var is set there); AVAILABILITY_POLL=0
turns it off, AVAILABILITY_POLL=1 turns it on anywhere else. Each run appends
only changes (availability/store.py), so a duplicate run is harmless.
"""
import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
FAST, SLOW = 10 * 60, 60 * 60


def enabled() -> bool:
    flag = (os.getenv("AVAILABILITY_POLL") or "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    return flag in ("1", "true", "yes", "on") or bool(os.getenv("RENDER"))


def interval(now: datetime = None) -> int:
    now = (now or datetime.now(ET)).astimezone(ET)
    return FAST if now.hour >= 10 else SLOW


def run_once(log=print) -> dict:
    from database.db_updater import SessionLocal
    from availability import store
    db = SessionLocal()
    try:
        return store.refresh(db, log=log)
    finally:
        db.close()


async def loop():
    await asyncio.sleep(30)                  # let the app finish booting first
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception as exc:  # noqa: BLE001 - never let the loop die
            print(f"⚠️  availability poll: {type(exc).__name__}: {exc}")
        await asyncio.sleep(interval())


def start():
    if not enabled():
        return None
    print("🩺 availability poller on (injury statuses every 10 min from 10:00 ET)")
    return asyncio.get_running_loop().create_task(loop())
