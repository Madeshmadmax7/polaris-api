from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.models.models import User
from app.utils.auth import get_current_user
from app.services.gamification_service import (
    get_skill_tree_with_progress,
    get_user_badges,
    generate_daily_quests,
    get_user_gamification_profile,
)

router = APIRouter(prefix="/gamification", tags=["gamification"])


@router.get("/profile")
def get_profile(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get user XP, level progress, badges, and completed chapters."""
    return get_user_gamification_profile(db, user.id)


@router.get("/skills")
def get_skills(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get the dynamic skill tree configured in the database."""
    return get_skill_tree_with_progress(db, user.id)


@router.get("/badges")
def get_badges(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get all available badges and user's unlock status."""
    return get_user_badges(db, user.id)


@router.get("/quests")
def get_quests(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get user's daily quests."""
    return generate_daily_quests(db, user.id)
