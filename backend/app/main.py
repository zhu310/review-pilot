"""FastAPI application entrypoint for Campus Agent."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401
from app.config import settings
from app.db.base import Base
from app.db.session import get_engine, get_sessionmaker
from app.routes.platform import ensure_database_schema, seed_database
from app.routes.platform import router as platform_router

app = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(platform_router, prefix="/api")


@app.on_event("startup")
def startup():
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    ensure_database_schema(engine)
    db = get_sessionmaker()()
    try:
        seed_database(db)
    finally:
        db.close()


@app.get("/")
def root():
    return {
        "name": "Campus Agent",
        "status": "running",
        "modules": [
            "role based workspace",
            "configurable task engine",
            "material review",
            "evidence tracking",
            "human review",
        ],
    }
