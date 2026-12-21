from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.dependencies import DB, Verified, csrf
from app.schemas.goals import (
    GoalContributionCreate,
    GoalContributionResponse,
    GoalCreate,
    GoalResponse,
    GoalUpdate,
)
from app.services import goal_service as goals

router = APIRouter(prefix="/goals", tags=["Goals"], dependencies=[Depends(csrf)])


@router.get("", response_model=list[GoalResponse])
def list_goals(user: Verified, db: DB, include_archived: bool = False):
    return goals.list_goals(db, user.id, include_archived=include_archived)


@router.post("", response_model=GoalResponse, status_code=201)
def create_goal(data: GoalCreate, user: Verified, db: DB):
    result = goals.create_goal(db, user, data)
    db.commit()
    return result


@router.get("/{goal_id}", response_model=GoalResponse)
def get_goal(goal_id: UUID, user: Verified, db: DB):
    return goals.get_goal(db, user.id, goal_id)


@router.patch("/{goal_id}", response_model=GoalResponse)
def update_goal(goal_id: UUID, data: GoalUpdate, user: Verified, db: DB):
    result = goals.update_goal(db, user, goal_id, data)
    db.commit()
    return result


@router.post("/{goal_id}/archive", response_model=GoalResponse)
def archive_goal(goal_id: UUID, user: Verified, db: DB):
    result = goals.archive_goal(db, user, goal_id, archived=True)
    db.commit()
    return result


@router.post("/{goal_id}/restore", response_model=GoalResponse)
def restore_goal(goal_id: UUID, user: Verified, db: DB):
    result = goals.archive_goal(db, user, goal_id, archived=False)
    db.commit()
    return result


@router.post("/{goal_id}/complete", response_model=GoalResponse)
def complete_goal(goal_id: UUID, user: Verified, db: DB):
    result = goals.set_goal_status(db, user, goal_id, status="COMPLETED")
    db.commit()
    return result


@router.post("/{goal_id}/pause", response_model=GoalResponse)
def pause_goal(goal_id: UUID, user: Verified, db: DB):
    result = goals.set_goal_status(db, user, goal_id, status="PAUSED")
    db.commit()
    return result


@router.post("/{goal_id}/resume", response_model=GoalResponse)
def resume_goal(goal_id: UUID, user: Verified, db: DB):
    result = goals.set_goal_status(db, user, goal_id, status="ACTIVE")
    db.commit()
    return result


@router.get("/{goal_id}/contributions", response_model=list[GoalContributionResponse])
def list_contributions(goal_id: UUID, user: Verified, db: DB):
    return goals.list_contributions(db, user.id, goal_id)


@router.post("/{goal_id}/contributions", status_code=201)
def add_contribution(goal_id: UUID, data: GoalContributionCreate, user: Verified, db: DB):
    result = goals.add_contribution(db, user, goal_id, data)
    db.commit()
    return result
