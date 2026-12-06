
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.v1.auth import router as auth_router

app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Authentication routes
app.include_router(
    auth_router,
    prefix="/api/v1",
)

@app.get("/")
def root():
    return {
        "message": "Wildberries Stock Synchronization API"
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }
