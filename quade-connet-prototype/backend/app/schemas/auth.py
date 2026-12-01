from typing import Optional
from pydantic import BaseModel, Field
from app.models.user import UserRole
from app.schemas.user import UserResponse


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=255)
    phone: str = Field(..., min_length=5, max_length=30)
    password: str = Field(..., min_length=6, max_length=128)
    role: UserRole = UserRole.USER
    organization_id: Optional[str] = None


class SendOTPRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    name: Optional[str] = None
    phone: Optional[str] = None
    password: Optional[str] = None
    role: UserRole = UserRole.USER
    organization_id: Optional[str] = None


class VerifyOTPRequest(BaseModel):
    email: str
    otp: str = Field(..., min_length=6, max_length=6)


class ResendOTPRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)


class LoginRequest(BaseModel):
    identifier: str = Field(..., description="Email address or Phone number")
    password: str = Field(..., min_length=4)


class RefreshTokenRequest(BaseModel):
    refresh_token: Optional[str] = None


class GoogleOAuthRequest(BaseModel):
    credential: Optional[str] = None
    email: Optional[str] = None
    name: Optional[str] = None
    picture: Optional[str] = None
    role: Optional[UserRole] = UserRole.USER


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    user: UserResponse
