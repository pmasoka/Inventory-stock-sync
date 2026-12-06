from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import User
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token
)


def register_user(
    db: Session,
    username: str,
    email: str,
    password: str
) -> User:

    email = email.strip().lower()
    username = username.strip()

    existing_user = db.scalar(
        select(User).where(
            or_(
                User.username == username,
                User.email == email
            )
        )
    )

    if existing_user:
        raise ValueError("Username or email already exists")

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(password)
    )

    try:
        db.add(user)
        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()
        raise ValueError("Username or email already exists")

    return user


def authenticate_user(
    db: Session,
    email: str,
    password: str
) -> tuple[User, str] | None:

    email = email.strip().lower()

    user = db.scalar(
        select(User).where(User.email == email)
    )

    if not user:
        return None

    if not verify_password(
        password,
        user.hashed_password
    ):
        return None

    if not user.is_active:
        return None

    token = create_access_token(user.id)

    return user, token