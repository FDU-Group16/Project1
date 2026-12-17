"""D-02 boundary validation. Business JSON uses camelCase."""

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Name = Annotated[str, Field(strict=True, min_length=1, max_length=60)]
Department = Annotated[str, Field(strict=True, min_length=1, max_length=80)]
Number = Annotated[str, Field(strict=True, min_length=1, max_length=10)]
RoomCode = Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,20}$")]
Building = Annotated[str, Field(min_length=1, max_length=30)]
Floor = Annotated[int, Field(ge=-2, le=30)]
Capacity = Annotated[int, Field(ge=1, le=500)]
RoomType = Literal["STUDY_ROOM", "CLASSROOM", "LECTURE_HALL", "OTHER"]
Facility = Literal["PROJECTOR", "AIR_CONDITIONER", "WHITEBOARD", "MICROPHONE", "COMPUTER"]
SocketType = Literal["NONE", "FIXED", "RAIL"]
HourStart = Annotated[int, Field(strict=True, ge=0, le=23)]
HourEnd = Annotated[int, Field(strict=True, ge=1, le=24)]
Weekday = Annotated[int, Field(strict=True, ge=0, le=6)]
Weekdays = Annotated[list[Weekday], Field(min_length=1, max_length=7)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    @field_validator("weekdays", check_fields=False)
    @classmethod
    def unique_weekdays(cls, value):
        if value is not None and len(set(value)) != len(value):
            raise ValueError("weekdays must be unique")
        return sorted(value) if value is not None else value

    @model_validator(mode="after")
    def valid_hours(self):
        start, end = getattr(self, "openHour", None), getattr(self, "closeHour", None)
        if start is not None and end is not None and start >= end:
            raise ValueError("openHour must precede closeHour")
        return self


class RoomCreate(Input):
    code: RoomCode
    building: Building
    floor: Floor
    roomType: RoomType
    capacity: Capacity
    seatReservable: bool
    roomReservable: bool
    facilities: list[Facility] = Field(default_factory=list)
    name: Name
    departmentId: Department | None = None
    openHour: HourStart
    closeHour: HourEnd
    weekdays: Weekdays
    active: bool = True


class Patch(Input):
    @model_validator(mode="after")
    def valid_patch(self):
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for name in self.model_fields_set:
            if name != "departmentId" and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class RoomPatch(Patch):
    building: Building | None = None
    floor: Floor | None = None
    roomType: RoomType | None = None
    capacity: Capacity | None = None
    seatReservable: bool | None = None
    roomReservable: bool | None = None
    facilities: list[Facility] | None = None
    name: Name | None = None
    departmentId: Department | None = None
    openHour: HourStart | None = None
    closeHour: HourEnd | None = None
    weekdays: Weekdays | None = None
    active: bool | None = None


class SeatCreate(Input):
    number: Number
    socketType: SocketType = "NONE"
    active: bool = True


class SeatPatch(Patch):
    number: Number | None = None
    socketType: SocketType | None = None
    active: bool | None = None
