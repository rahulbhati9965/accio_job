from sqlalchemy import select
from app.config import get_settings
from app.core.security import hash_password
from app.db.models import Match, User
from app.db.session import AsyncSessionLocal, init_db


async def seed_database() -> None:
    settings = get_settings()
    await init_db()

    async with AsyncSessionLocal() as db:
        # Ensure admin user exists
        admin_email = settings.admin_email.lower()
        res = await db.execute(select(User).where(User.email == admin_email))
        admin = res.scalar_one_or_none()
        if admin is None:
            db.add(
                User(
                    email=admin_email,
                    password_hash=hash_password(settings.admin_password),
                    name=settings.admin_name,
                    role="admin",
                )
            )
        elif admin.role != "admin":
            admin.role = "admin"

        # Ensure always-live demo match exists
        res_m = await db.execute(select(Match).where(Match.id == settings.demo_match_id))
        demo = res_m.scalar_one_or_none()
        if demo is None:
            db.add(
                Match(
                    id=settings.demo_match_id,
                    title="IND vs AUS — Live T5 Showdown",
                    team_a="India",
                    team_b="Australia",
                    overs_per_innings=settings.demo_overs_per_innings,
                    status="live",
                    cycle=1,
                    current_innings=1,
                    last_seq=0,
                    target=None,
                    simulator_paused=False,
                )
            )

        await db.commit()


if __name__ == "__main__":
    import asyncio

    asyncio.run(seed_database())
    print("Seed completed.")
