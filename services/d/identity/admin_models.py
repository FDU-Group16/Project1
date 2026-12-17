"""D-01 user and role management request and response models."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DisplayName = Annotated[str, Field(min_length=1, max_length=40)]
DepartmentCode = Annotated[str, Field(min_length=1, max_length=80)]
Username = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{3,32}$")]
RoleCode = Annotated[str, Field(pattern=r"^[A-Z_]{2,32}$")]
RoleName = Annotated[str, Field(min_length=1, max_length=20)]
Description = Annotated[str, Field(max_length=100)]
Email = Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@.]+(\.[^\s@.]+)+$")]
Roles = Annotated[list[RoleCode], Field(min_length=1)]
Permissions = Annotated[list[str], Field(min_length=1)]
UserType = Literal["STUDENT", "STAFF"]
Status = Literal["ACTIVE", "DISABLED"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Patch(Input):
    @model_validator(mode="after")
    def provided_fields(self):
        if not self.model_fields_set:
            raise ValueError("至少提供一个待修改字段")
        for field in self.model_fields_set:
            if field != "email" and getattr(self, field) is None:
                raise ValueError(f"{field} 不能为空")
        return self


class UserCreate(Input):
    username: Username
    displayName: DisplayName
    userType: UserType
    departmentId: DepartmentCode
    email: Email | None = None
    roles: Roles
    status: Status = "ACTIVE"


class UserPatch(Patch):
    displayName: DisplayName | None = None
    userType: UserType | None = None
    departmentId: DepartmentCode | None = None
    email: Email | None = None
    roles: Roles | None = None


class UserView(BaseModel):
    id: str
    username: str
    displayName: str
    userType: UserType
    departmentId: str
    departmentName: str
    email: str | None
    status: Status
    roles: list[str]


class CreatedUser(UserView):
    initialPassword: str


class InitialPassword(BaseModel):
    id: str
    initialPassword: str


class UserPage(BaseModel):
    items: list[UserView]
    total: int


class RoleCreate(Input):
    code: RoleCode
    name: RoleName
    description: Description = ""
    permissions: Permissions


class RolePatch(Patch):
    name: RoleName | None = None
    description: Description | None = None
    permissions: Permissions | None = None


class RoleView(BaseModel):
    code: str
    name: str
    description: str
    builtin: bool
    permissions: list[str]


class RolePage(BaseModel):
    items: list[RoleView]
    total: int


class PermissionView(BaseModel):
    code: str
    description: str


class PermissionList(BaseModel):
    items: list[PermissionView]
