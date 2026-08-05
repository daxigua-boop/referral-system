"""Aggregated v1 router."""

from fastapi import APIRouter

from app.api.v1.routers import auth, referrals, stats, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(referrals.router)
api_router.include_router(stats.router)
