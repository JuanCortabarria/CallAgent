"""Shared contracts for tools, bookings, and business configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import Enum
from typing import Any


class ToolStatus(str, Enum):
    OK = "ok"
    ERROR = "error"
    DENIED = "denied"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class ToolResult:
    status: ToolStatus
    reason_code: str
    safe_user_message: str
    data: dict[str, Any] = field(default_factory=dict)
    trace_id: str = ""

    @classmethod
    def ok(
        cls,
        *,
        reason_code: str = "ok",
        safe_user_message: str = "",
        data: dict[str, Any] | None = None,
        trace_id: str = "",
    ) -> "ToolResult":
        return cls(
            status=ToolStatus.OK,
            reason_code=reason_code,
            safe_user_message=safe_user_message,
            data=data or {},
            trace_id=trace_id,
        )

    @classmethod
    def denied(cls, reason_code: str, safe_user_message: str) -> "ToolResult":
        return cls(
            status=ToolStatus.DENIED,
            reason_code=reason_code,
            safe_user_message=safe_user_message,
        )

    @classmethod
    def conflict(
        cls,
        reason_code: str,
        safe_user_message: str,
        data: dict[str, Any] | None = None,
    ) -> "ToolResult":
        return cls(
            status=ToolStatus.CONFLICT,
            reason_code=reason_code,
            safe_user_message=safe_user_message,
            data=data or {},
        )

    @classmethod
    def error(cls, reason_code: str, safe_user_message: str) -> "ToolResult":
        return cls(
            status=ToolStatus.ERROR,
            reason_code=reason_code,
            safe_user_message=safe_user_message,
        )


@dataclass(frozen=True)
class Service:
    service_type: str
    display_name: str
    duration_minutes: int
    price: str


@dataclass(frozen=True)
class StaffMember:
    staff_id: str
    name: str
    services: tuple[str, ...]


@dataclass(frozen=True)
class DayHours:
    open: time
    close: time


@dataclass(frozen=True)
class SalonConfig:
    tenant_id: str
    business_name: str
    timezone: str
    services: dict[str, Service]
    staff: dict[str, StaffMember]
    weekly_hours: dict[int, DayHours | None]
    buffer_minutes: int
    min_advance_hours: int
    max_advance_days: int
    hold_minutes: int


@dataclass(frozen=True)
class BookingRequest:
    customer_name: str
    customer_phone: str
    service_type: str
    booking_date: date
    start_time: time
    timezone: str = "America/Montevideo"
    staff_id: str = "any"
    customer_email: str | None = None
    notes: str | None = None


class BookingStatus(str, Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass
class Booking:
    booking_id: str
    staff_id: str
    service_type: str
    start_at: datetime
    end_at: datetime
    customer_name: str
    customer_phone: str
    status: BookingStatus
    customer_email: str | None = None
    notes: str | None = None
    hold_expires_at: datetime | None = None
    idempotency_key: str | None = None

