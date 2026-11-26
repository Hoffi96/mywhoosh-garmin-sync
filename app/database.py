from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import DATA_DIR
from app.models import Base

engine = create_engine(f"sqlite:///{DATA_DIR / 'mywhoosh.db'}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    Base.metadata.create_all(bind=engine)

    with engine.begin() as connection:
        columns = connection.execute(text("PRAGMA table_info(activities)")).fetchall()
        column_names = {column[1] for column in columns}

        if "activity_file_id" not in column_names:
            connection.execute(text("ALTER TABLE activities ADD COLUMN activity_file_id VARCHAR(128)"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
