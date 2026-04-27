"""In-memory calendar sandbox for the salon MVP."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from agent.models import (
    Booking,
    BookingRequest,
    BookingStatus,
    SalonConfig,
    ToolResult,
)


class MockCalendar:
    def __init__(
        self,
        config: SalonConfig,
        *,
        seed_bookings: list[Booking] | None = None,
    ) -> None:
        self.config = config
        self._bookings: dict[str, Booking] = {}
        self._holds_by_idempotency_key: dict[str, str] = {}
        self._next_id = 1

        for booking in seed_bookings or []:
            self._bookings[booking.booking_id] = booking

    @classmethod
    def with_demo_data(cls, config: SalonConfig) -> "MockCalendar":
        tz = ZoneInfo(config.timezone)

        def at(day: date, hour: int, minute: int = 0) -> datetime:
            return datetime.combine(day, time(hour, minute), tzinfo=tz)

        return cls(
            config,
            seed_bookings=[
                Booking(
                    booking_id="demo_001",
                    staff_id="ana",
                    service_type="coloracion",
                    start_at=at(date(2026, 4, 27), 10),
                    end_at=at(date(2026, 4, 27), 12, 10),
                    customer_name="Cliente Demo",
                    customer_phone="+59800000000",
                    status=BookingStatus.CONFIRMED,
                ),
                Booking(
                    booking_id="demo_002",
                    staff_id="sofia",
                    service_type="manicura",
                    start_at=at(date(2026, 4, 27), 15),
                    end_at=at(date(2026, 4, 27), 16, 10),
                    customer_name="Cliente Demo",
                    customer_phone="+59800000000",
                    status=BookingStatus.CONFIRMED,
                ),
                Booking(
                    booking_id="demo_003",
                    staff_id="ana",
                    service_type="corte_mujer",
                    start_at=at(date(2026, 4, 28), 17),
                    end_at=at(date(2026, 4, 28), 17, 55),
                    customer_name="Cliente Demo",
                    customer_phone="+59800000000",
                    status=BookingStatus.CONFIRMED,
                ),
            ],
        )

    def check_freebusy(
        self,
        request: BookingRequest,
        *,
        now: datetime | None = None,
    ) -> ToolResult:
        validation = self._validate_request(request, now=now)
        if validation.status.value != "ok":
            return validation

        self._expire_holds(now=now)
        start_at, end_at = self._request_interval(request)

        for staff_id in self._eligible_staff_ids(request):
            conflicts = self._find_conflicts(staff_id, start_at, end_at)
            if not conflicts:
                return ToolResult.ok(
                    reason_code="slot_available",
                    safe_user_message="Tengo ese horario disponible.",
                    data={
                        "available": True,
                        "staff_id": staff_id,
                        "start_at": start_at.isoformat(),
                        "end_at": end_at.isoformat(),
                    },
                )

        return ToolResult.conflict(
            "slot_occupied",
            "Ese horario no esta disponible. Te puedo ofrecer otro cercano.",
            data={"available": False},
        )

    def hold_slot(
        self,
        request: BookingRequest,
        *,
        idempotency_key: str,
        now: datetime | None = None,
    ) -> ToolResult:
        existing_id = self._holds_by_idempotency_key.get(idempotency_key)
        if existing_id:
            existing = self._bookings[existing_id]
            return ToolResult.ok(
                reason_code="hold_already_exists",
                safe_user_message="Ya tengo ese horario reservado temporalmente.",
                data=self._booking_data(existing),
            )

        freebusy = self.check_freebusy(request, now=now)
        if freebusy.status.value != "ok":
            return freebusy

        current_time = self._now(now)
        staff_id = str(freebusy.data["staff_id"])
        start_at, end_at = self._request_interval(request)
        booking = Booking(
            booking_id=self._new_booking_id("hold"),
            staff_id=staff_id,
            service_type=request.service_type,
            start_at=start_at,
            end_at=end_at,
            customer_name=request.customer_name,
            customer_phone=request.customer_phone,
            customer_email=request.customer_email,
            notes=request.notes,
            status=BookingStatus.HELD,
            hold_expires_at=current_time + timedelta(minutes=self.config.hold_minutes),
            idempotency_key=idempotency_key,
        )
        self._bookings[booking.booking_id] = booking
        self._holds_by_idempotency_key[idempotency_key] = booking.booking_id
        return ToolResult.ok(
            reason_code="hold_created",
            safe_user_message="Te reserve ese horario por unos minutos.",
            data=self._booking_data(booking),
        )

    def confirm_slot(
        self,
        hold_id: str,
        *,
        now: datetime | None = None,
    ) -> ToolResult:
        self._expire_holds(now=now)
        booking = self._bookings.get(hold_id)
        if booking is None:
            return ToolResult.denied(
                "hold_not_found",
                "No encontre una reserva temporal vigente para confirmar.",
            )
        if booking.status is not BookingStatus.HELD:
            return ToolResult.denied(
                "hold_not_active",
                "No encontre una reserva temporal vigente para confirmar.",
            )

        booking.status = BookingStatus.CONFIRMED
        booking.hold_expires_at = None
        return ToolResult.ok(
            reason_code="booking_confirmed",
            safe_user_message="Listo, tu reserva quedo confirmada.",
            data=self._booking_data(booking),
        )

    def list_bookings(self) -> list[Booking]:
        return list(self._bookings.values())

    def _validate_request(
        self,
        request: BookingRequest,
        *,
        now: datetime | None,
    ) -> ToolResult:
        if request.timezone != self.config.timezone:
            return ToolResult.denied(
                "invalid_timezone",
                "Necesito trabajar con la zona horaria del salon.",
            )
        if not request.customer_name.strip():
            return ToolResult.denied("missing_customer_name", "Necesito tu nombre.")
        if not request.customer_phone.strip():
            return ToolResult.denied("missing_customer_phone", "Necesito tu telefono.")
        if request.service_type not in self.config.services:
            return ToolResult.denied(
                "unknown_service",
                "No tengo ese servicio confirmado en el catalogo.",
            )
        if request.staff_id != "any":
            staff = self.config.staff.get(request.staff_id)
            if staff is None:
                return ToolResult.denied(
                    "unknown_staff",
                    "No tengo ese profesional registrado.",
                )
            if request.service_type not in staff.services:
                return ToolResult.denied(
                    "staff_service_mismatch",
                    "Ese profesional no realiza ese servicio.",
                )

        start_at, end_at = self._request_interval(request)
        current_time = self._now(now)
        if start_at < current_time + timedelta(hours=self.config.min_advance_hours):
            return ToolResult.denied(
                "too_soon",
                "Para reservar necesito al menos 2 horas de anticipacion.",
            )
        if start_at > current_time + timedelta(days=self.config.max_advance_days):
            return ToolResult.denied(
                "too_far",
                "Puedo reservar con hasta 30 dias de anticipacion.",
            )

        hours = self.config.weekly_hours.get(request.booking_date.weekday())
        if hours is None:
            return ToolResult.denied(
                "closed_day",
                "Ese dia el salon esta cerrado.",
            )
        if start_at.time() < hours.open or end_at.time() > hours.close:
            return ToolResult.denied(
                "outside_business_hours",
                "Ese horario esta fuera del horario de atencion.",
            )

        return ToolResult.ok()

    def _eligible_staff_ids(self, request: BookingRequest) -> list[str]:
        if request.staff_id != "any":
            return [request.staff_id]
        return [
            staff.staff_id
            for staff in self.config.staff.values()
            if request.service_type in staff.services
        ]

    def _find_conflicts(
        self,
        staff_id: str,
        start_at: datetime,
        end_at: datetime,
    ) -> list[Booking]:
        return [
            booking
            for booking in self._bookings.values()
            if booking.staff_id == staff_id
            and booking.status in {BookingStatus.HELD, BookingStatus.CONFIRMED}
            and start_at < booking.end_at
            and end_at > booking.start_at
        ]

    def _request_interval(self, request: BookingRequest) -> tuple[datetime, datetime]:
        tz = ZoneInfo(self.config.timezone)
        service = self.config.services[request.service_type]
        start_at = datetime.combine(
            request.booking_date,
            request.start_time,
            tzinfo=tz,
        )
        end_at = start_at + timedelta(
            minutes=service.duration_minutes + self.config.buffer_minutes,
        )
        return start_at, end_at

    def _expire_holds(self, *, now: datetime | None) -> None:
        current_time = self._now(now)
        for booking in self._bookings.values():
            if (
                booking.status is BookingStatus.HELD
                and booking.hold_expires_at is not None
                and booking.hold_expires_at <= current_time
            ):
                booking.status = BookingStatus.EXPIRED

    def _now(self, now: datetime | None) -> datetime:
        if now is not None:
            if now.tzinfo is None:
                return now.replace(tzinfo=ZoneInfo(self.config.timezone))
            return now.astimezone(ZoneInfo(self.config.timezone))
        return datetime.now(ZoneInfo(self.config.timezone))

    def _new_booking_id(self, prefix: str) -> str:
        booking_id = f"{prefix}_{self._next_id:06d}"
        self._next_id += 1
        return booking_id

    def _booking_data(self, booking: Booking) -> dict[str, str | None]:
        return {
            "booking_id": booking.booking_id,
            "staff_id": booking.staff_id,
            "service_type": booking.service_type,
            "start_at": booking.start_at.isoformat(),
            "end_at": booking.end_at.isoformat(),
            "customer_name": booking.customer_name,
            "customer_phone": booking.customer_phone,
            "status": booking.status.value,
            "hold_expires_at": (
                booking.hold_expires_at.isoformat()
                if booking.hold_expires_at is not None
                else None
            ),
        }

