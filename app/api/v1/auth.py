from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.user import User

from app.schemas.user import (
    UserRegister,
    UserLogin,
    UserResponse
)

from app.schemas.token import TokenResponse

from app.services.auth_service import (
    register_user,
    authenticate_user
)

from app.api.dependencies import get_current_user


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


# REGISTER
@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):

    try:

        user = register_user(
            db=db,
            username=user_data.username,
            email=str(user_data.email),
            password=user_data.password
        )

        return user

    except ValueError as error:

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error)
        )


# LOGIN
@router.post(
    "/login",
    response_model=TokenResponse
)
def login(
    user_data: UserLogin,
    db: Session = Depends(get_db)
):

    result = authenticate_user(
        db=db,
        email=str(user_data.email),
        password=user_data.password
    )

    if result is None:

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    user, token = result

    return {
        "access_token": token,
        "token_type": "bearer"
    }


# CURRENT USER
@router.get(
    "/me",
    response_model=UserResponse
)
def get_me(
    current_user: User = Depends(get_current_user)
):

    return current_user