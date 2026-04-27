"""Deterministic policy checks for booking actions."""

from __future__ import annotations

from agent.models import BookingRequest, ToolResult, ToolStatus


REQUIRED_BOOKING_FIELDS = (
    "customer_name",
    "customer_phone",
    "service_type",
    "booking_date",
    "start_time",
    "timezone",
)


def validate_required_booking_fields(request: BookingRequest) -> ToolResult:
    missing = []
    for field_name in REQUIRED_BOOKING_FIELDS:
        value = getattr(request, field_name)
        if isinstance(value, str) and not value.strip():
            missing.append(field_name)
        elif value is None:
            missing.append(field_name)

    if missing:
        return ToolResult.denied(
            "missing_required_fields",
            "Me faltan algunos datos para poder avanzar con la reserva.",
        )
    return ToolResult.ok(reason_code="required_fields_present")


def can_create_hold(
    *,
    freebusy_result: ToolResult,
    user_confirmed: bool,
) -> ToolResult:
    if not user_confirmed:
        return ToolResult.denied(
            "user_confirmation_required",
            "Antes de reservar necesito que me confirmes los datos.",
        )
    if freebusy_result.status is not ToolStatus.OK:
        return ToolResult.denied(
            "availability_not_validated",
            "No puedo reservar sin validar disponibilidad.",
        )
    if freebusy_result.data.get("available") is not True:
        return ToolResult.denied(
            "slot_not_available",
            "Ese horario no esta disponible.",
        )
    return ToolResult.ok(reason_code="hold_allowed")


def can_confirm_slot(*, hold_result: ToolResult, user_confirmed: bool) -> ToolResult:
    if not user_confirmed:
        return ToolResult.denied(
            "user_confirmation_required",
            "Necesito tu confirmacion antes de cerrar la reserva.",
        )
    if hold_result.status is not ToolStatus.OK:
        return ToolResult.denied(
            "hold_required",
            "No puedo confirmar sin una reserva temporal vigente.",
        )
    if hold_result.data.get("status") != "held":
        return ToolResult.denied(
            "hold_required",
            "No puedo confirmar sin una reserva temporal vigente.",
        )
    return ToolResult.ok(reason_code="confirm_allowed")

