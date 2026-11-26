from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import DATA_DIR, INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD
from app.models import Activity, Base, User, UserCredential
from app.security import hash_password

engine = create_engine(
    f"sqlite:///{DATA_DIR / 'mywhoosh.db'}",
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    Base.metadata.create_all(bind=engine)

    with engine.begin() as connection:
        columns = connection.execute(text("PRAGMA table_info(activities)")).fetchall()
        column_names = {column[1] for column in columns}

        if "activity_file_id" not in column_names:
            connection.execute(
                text("ALTER TABLE activities ADD COLUMN activity_file_id VARCHAR(128)")
            )

        if "user_id" not in column_names:
            connection.execute(text("ALTER TABLE activities ADD COLUMN user_id INTEGER"))
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_activities_user_id "
                    "ON activities (user_id)"
                )
            )

    _create_initial_admin()


def _create_initial_admin():
    if not INITIAL_ADMIN_EMAIL or not INITIAL_ADMIN_PASSWORD:
        return

    email = INITIAL_ADMIN_EMAIL.strip().lower()
    db = SessionLocal()

    try:
        admin = db.query(User).filter(User.email == email).first()

        if not admin:
            admin = User(
                email=email,
                password_hash=hash_password(INITIAL_ADMIN_PASSWORD),
                role="admin",
                is_active=True,
            )
            db.add(admin)
            db.commit()
            db.refresh(admin)

        db.query(Activity).filter(Activity.user_id.is_(None)).update(
            {"user_id": admin.id},
            synchronize_session=False,
        )
        db.commit()
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
