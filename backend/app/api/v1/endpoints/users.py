from fastapi import APIRouter, Depends

from app.api.dependencies import DB, Verified, csrf
from app.repositories.user_repository import audit
from app.schemas.user import ProfileUpdate, UserResponse

router = APIRouter(prefix="/users", tags=["Profile"], dependencies=[Depends(csrf)])


@router.get("/me", response_model=UserResponse)
def me(user: Verified):
    return user


@router.patch("/me", response_model=UserResponse)
def update_me(data: ProfileUpdate, user: Verified, db: DB):
    user.full_name = data.full_name
    audit(db, user, "UPDATE")
    db.commit()
    return user
