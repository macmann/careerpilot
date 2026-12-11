from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    email: EmailStr
    password: SecretStr


class Password(Input):
    current_password: SecretStr
    new_password: SecretStr = Field(min_length=12, max_length=128)


class Account(Login):
    password: SecretStr = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)


class AccountUpdate(Input):
    role: str = Field(pattern=r"^(admin|user)$")
    status: str = Field(pattern=r"^(active|disabled)$")


class Timezone(Input):
    timezone: str = Field(max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Use an IANA timezone such as Europe/Berlin") from None
        return value


class Locale(Timezone):
    locale: str = Field(max_length=32, pattern=r"^[a-zA-Z]{2,3}([_-][a-zA-Z0-9]{2,8})*$")


class Profile(Locale):
    display_name: str = Field(min_length=1, max_length=120)
    country: str = Field(max_length=80)
    city: str = Field(max_length=100)
    description: str = Field(max_length=4000)


class Settings(Locale):
    execution_enabled: bool = True
    notifications_enabled: bool = False
    diagnostic_interval_minutes: int = Field(default=60, ge=1, le=1440)


class Schedule(Timezone):
    enabled: bool
    interval_minutes: int = Field(ge=1, le=1440)


class Credential(Input):
    secret: SecretStr = Field(min_length=1, max_length=8192)


class ResourceId(BaseModel):
    id: UUID


class WorkspaceView(ResourceId):
    name: str
    role: Literal["admin", "user"]


class AccountView(ResourceId):
    email: EmailStr
    display_name: str
    role: Literal["admin", "user"]
    status: Literal["active", "disabled"]


class SessionView(ResourceId):
    platform_admin: bool
    email: EmailStr
    display_name: str
    role: Literal["admin", "user"]
    workspace_id: UUID
    workspace_name: str
    must_change_password: bool
    csrf: str


class CredentialReceipt(ResourceId):
    provider: str
    masked: str


class CredentialView(CredentialReceipt):
    credential_type: str
    status: str
    created_at: datetime
    updated_at: datetime


class FileView(ResourceId):
    original_filename: str
    mime_type: str
    size: int
    checksum: str
    category: str
    created_at: datetime


class RunReceipt(ResourceId):
    status: Literal["queued", "running", "succeeded", "failed"]


class RunView(RunReceipt):
    run_type: str
    trigger_type: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_summary: str | None
    result: dict | None
    correlation_id: UUID


class AuditView(ResourceId):
    actor_user_id: UUID | None
    event_type: str
    resource_type: str
    resource_id: UUID | None
    details: dict
    correlation_id: UUID
    created_at: datetime


class ScheduleView(Schedule):
    next_execution_at: datetime | None
    last_execution_at: datetime | None
