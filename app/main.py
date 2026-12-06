from fastapi import FastAPI

from app.core.config import settings
from app.api.v1.auth import router as auth_router


app = FastAPI(
    title=settings.APP_NAME,
    description="Wildberries Stock Synchronization API",
    version="1.0.0",
    debug=settings.DEBUG
)


# Authentication routes
app.include_router(
    auth_router,
    prefix="/api/v1"
)


@app.get("/", tags=["General"])
def root():

    return {
        "message": "Wildberries Stock Synchronization API",
        "status": "running"
    }


@app.get("/health", tags=["General"])
def health():

    return {
        "status": "healthy"
    }