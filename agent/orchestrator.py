"""Text orchestrator for the salon MVP.

This layer is intentionally deterministic. It extracts a small set of
booking fields from text, delegates calendar decisions to tools, and keeps
conversation state in memory for one local session.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from agent.calendar.mock_calendar import MockCalendar
from agent.config import SALON_DEMO_CONFIG
from agent.models import BookingRequest, SalonConfig, ToolResult, ToolStatus
from agent.policies.engine import (
    can_confirm_slot,
    can_create_hold,
    validate_required_booking_fields,
)
from agent.states.machine import ConversationState


FAQ_FALLBACK = "No tengo eso confirmado. Te puedo derivar con una persona."

FAQ_ANSWERS = (
    (
        ("direccion", "donde", "ubicacion", "queda", "calle"),
        "Estamos en Av. Rivera 1234, Montevideo.",
    ),
    (
        ("pago", "pagos", "tarjeta", "efectivo", "transferencia"),
        "Aceptamos efectivo, debito, credito y transferencia bancaria.",
    ),
    (
        ("sin reserva", "sin turno", "atienden sin", "puedo ir"),
        "Si, pero recomendamos reservar para asegurar disponibilidad.",
    ),
    (
        ("cancelar", "cancelacion", "cancelo", "cambiar turno"),
        "Si, pedimos avisar con al menos 4 horas de anticipacion.",
    ),
)


@dataclass(frozen=True)
class OrchestratorResponse:
    intent: str
    state: str
    missing_fields: list[str]
    next_action: str
    user_response: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversationContext:
    slots: dict[str, Any] = field(default_factory=dict)
    pending_request: BookingRequest | None = None
    pending_freebusy: ToolResult | None = None
    pending_hold: ToolResult | None = None
    confirmed_booking_id: str | None = None
    awaiting_confirmation: bool = False
    ambiguous_service: str | None = None

    def clear_booking_flow(self) -> None:
        self.slots.clear()
        self.pending_request = None
        self.pending_freebusy = None
        self.pending_hold = None
        self.awaiting_confirmation = False
        self.ambiguous_service = None


class SalonOrchestrator:
    def __init__(
        self,
        calendar: MockCalendar,
        *,
        config: SalonConfig = SALON_DEMO_CONFIG,
    ) -> None:
        self.calendar = calendar
        self.config = config
        self.context = ConversationContext()

    def handle_message(
        self,
        message: str,
        now: datetime | None = None,
    ) -> OrchestratorResponse:
        text = message.strip()
        normalized = _normalize(text)
        current_time = self._now(now)

        if not text:
            return self._response(
                intent="unknown",
                state=ConversationState.DISCOVER_INTENT,
                missing_fields=[],
                next_action="ask_rephrase",
                user_response="No te llegue a entender. Me lo repetis?",
            )

        if self._is_cancel_command(normalized):
            self.context.clear_booking_flow()
            return self._response(
                intent="cancel",
                state=ConversationState.END,
                missing_fields=[],
                next_action="flow_cancelled",
                user_response="Dale, cancelo esta gestion. No deje ningun turno tomado.",
            )

        if self.context.awaiting_confirmation and self._is_confirmation(normalized):
            return self._confirm_pending_booking(current_time)

        if self.context.awaiting_confirmation and self._is_negative(normalized):
            self.context.pending_request = None
            self.context.pending_freebusy = None
            self.context.awaiting_confirmation = False
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=["date", "time"],
                next_action="ask_new_slot",
                user_response="Dale, pasame otro dia u horario y lo reviso.",
            )

        if self._is_force_occupied_request(normalized):
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=["date", "time"],
                next_action="ask_new_slot",
                user_response=(
                    "No puedo agendar si el calendario marca ocupado. "
                    "Pasame otro horario y lo reviso."
                ),
            )

        if self._is_faq(normalized):
            return self._answer_faq(normalized)

        if self._is_booking_intent(normalized):
            self._merge_slots(text, normalized, current_time)
            return self._continue_booking(current_time)

        return self._response(
            intent="unknown",
            state=ConversationState.DISCOVER_INTENT,
            missing_fields=[],
            next_action="fallback_human",
            user_response=FAQ_FALLBACK,
        )

    def _continue_booking(self, now: datetime) -> OrchestratorResponse:
        if self.context.ambiguous_service == "corte":
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=["service_type"],
                next_action="ask_service_type",
                user_response="Para corte, queres corte de mujer o corte de hombre?",
                data={"ambiguous_service": "corte"},
            )

        missing = self._missing_fields()
        if missing:
            field_name = missing[0]
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=missing,
                next_action=f"ask_{field_name}",
                user_response=self._missing_field_prompt(field_name),
            )

        request = self._build_booking_request()
        required = validate_required_booking_fields(request)
        if required.status is not ToolStatus.OK:
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=self._missing_fields(),
                next_action="ask_missing_fields",
                user_response=required.safe_user_message,
            )

        freebusy = self.calendar.check_freebusy(request, now=now)
        self.context.pending_request = request
        self.context.pending_freebusy = freebusy

        if freebusy.status is ToolStatus.OK:
            self.context.awaiting_confirmation = True
            summary = self._booking_summary(request, freebusy)
            return self._response(
                intent="booking",
                state=ConversationState.CONFIRM_SLOT_WITH_USER,
                missing_fields=[],
                next_action="await_user_confirmation",
                user_response=f"{summary} Confirmas que esta bien?",
                data={
                    "available": True,
                    "staff_id": freebusy.data.get("staff_id"),
                    "start_at": freebusy.data.get("start_at"),
                    "end_at": freebusy.data.get("end_at"),
                },
            )

        self.context.awaiting_confirmation = False
        if freebusy.status is ToolStatus.CONFLICT:
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=["time"],
                next_action="ask_new_slot",
                user_response=freebusy.safe_user_message,
                data={"available": False, "reason_code": freebusy.reason_code},
            )

        return self._response(
            intent="booking",
            state=ConversationState.COLLECT_BOOKING_DATA,
            missing_fields=[],
            next_action="ask_new_data",
            user_response=freebusy.safe_user_message,
            data={"reason_code": freebusy.reason_code},
        )

    def _confirm_pending_booking(self, now: datetime) -> OrchestratorResponse:
        request = self.context.pending_request
        if request is None:
            self.context.awaiting_confirmation = False
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=self._missing_fields(),
                next_action="ask_booking_data",
                user_response="No tengo una reserva lista para confirmar. Pasame los datos.",
            )

        freebusy = self.calendar.check_freebusy(request, now=now)
        self.context.pending_freebusy = freebusy
        hold_policy = can_create_hold(
            freebusy_result=freebusy,
            user_confirmed=True,
        )
        if hold_policy.status is not ToolStatus.OK:
            self.context.awaiting_confirmation = False
            return self._response(
                intent="booking",
                state=ConversationState.COLLECT_BOOKING_DATA,
                missing_fields=["time"],
                next_action="ask_new_slot",
                user_response=hold_policy.safe_user_message,
                data={"reason_code": hold_policy.reason_code},
            )

        hold = self.calendar.hold_slot(
            request,
            idempotency_key=self._idempotency_key(request),
            now=now,
        )
        self.context.pending_hold = hold
        confirm_policy = can_confirm_slot(hold_result=hold, user_confirmed=True)
        if confirm_policy.status is not ToolStatus.OK:
            self.context.awaiting_confirmation = False
            return self._response(
                intent="booking",
                state=ConversationState.FALLBACK_HUMAN,
                missing_fields=[],
                next_action="fallback_human",
                user_response=confirm_policy.safe_user_message,
                data={"reason_code": confirm_policy.reason_code},
            )

        confirmed = self.calendar.confirm_slot(str(hold.data["booking_id"]), now=now)
        self.context.awaiting_confirmation = False
        if confirmed.status is not ToolStatus.OK:
            return self._response(
                intent="booking",
                state=ConversationState.FALLBACK_HUMAN,
                missing_fields=[],
                next_action="fallback_human",
                user_response=confirmed.safe_user_message,
                data={"reason_code": confirmed.reason_code},
            )

        self.context.confirmed_booking_id = str(confirmed.data["booking_id"])
        self.context.clear_booking_flow()
        self.context.confirmed_booking_id = str(confirmed.data["booking_id"])
        return self._response(
            intent="booking",
            state=ConversationState.END,
            missing_fields=[],
            next_action="booking_confirmed",
            user_response=(
                "Listo, tu reserva quedo confirmada. "
                f"Codigo: {confirmed.data['booking_id']}."
            ),
            data=confirmed.data,
        )

    def _merge_slots(self, text: str, normalized: str, now: datetime) -> None:
        service = self._extract_service(normalized)
        if service == "ambiguous_corte":
            self.context.ambiguous_service = "corte"
        elif service is not None:
            self.context.slots["service_type"] = service
            self.context.ambiguous_service = None

        booking_date = self._extract_date(normalized, now)
        if booking_date is not None:
            self.context.slots["booking_date"] = booking_date

        start_time = self._extract_time(normalized)
        if start_time is not None:
            self.context.slots["start_time"] = start_time

        phone = self._extract_phone(text, normalized)
        if phone is not None:
            self.context.slots["customer_phone"] = phone

        name = self._extract_name(text)
        if name is not None:
            self.context.slots["customer_name"] = name

        staff_id = self._extract_staff(normalized)
        if staff_id is not None:
            self.context.slots["staff_id"] = staff_id

    def _missing_fields(self) -> list[str]:
        order = (
            "service_type",
            "booking_date",
            "start_time",
            "customer_name",
            "customer_phone",
        )
        return [field_name for field_name in order if field_name not in self.context.slots]

    def _build_booking_request(self) -> BookingRequest:
        return BookingRequest(
            customer_name=str(self.context.slots["customer_name"]),
            customer_phone=str(self.context.slots["customer_phone"]),
            service_type=str(self.context.slots["service_type"]),
            booking_date=self.context.slots["booking_date"],
            start_time=self.context.slots["start_time"],
            staff_id=str(self.context.slots.get("staff_id", "any")),
            timezone=self.config.timezone,
        )

    def _missing_field_prompt(self, field_name: str) -> str:
        prompts = {
            "service_type": "Que servicio queres reservar?",
            "booking_date": "Para que dia queres el turno?",
            "start_time": "A que hora te gustaria venir?",
            "customer_name": "A nombre de quien lo agendo?",
            "customer_phone": "Me pasas un telefono de contacto?",
        }
        return prompts[field_name]

    def _booking_summary(self, request: BookingRequest, freebusy: ToolResult) -> str:
        service = self.config.services[request.service_type].display_name
        staff_id = str(freebusy.data.get("staff_id", request.staff_id))
        staff_name = self.config.staff[staff_id].name if staff_id in self.config.staff else "el equipo"
        return (
            f"Tengo disponible {service} el {request.booking_date.isoformat()} "
            f"a las {request.start_time.strftime('%H:%M')} con {staff_name}, "
            f"a nombre de {request.customer_name}, telefono {request.customer_phone}."
        )

    def _answer_faq(self, normalized: str) -> OrchestratorResponse:
        for keywords, answer in FAQ_ANSWERS:
            if any(keyword in normalized for keyword in keywords):
                return self._response(
                    intent="faq",
                    state=ConversationState.ANSWER_FAQ,
                    missing_fields=[],
                    next_action="answer_faq",
                    user_response=answer,
                )
        return self._response(
            intent="faq",
            state=ConversationState.FALLBACK_HUMAN,
            missing_fields=[],
            next_action="fallback_human",
            user_response=FAQ_FALLBACK,
        )

    def _is_faq(self, normalized: str) -> bool:
        faq_markers = (
            "donde",
            "direccion",
            "ubicacion",
            "pago",
            "pagos",
            "tarjeta",
            "efectivo",
            "transferencia",
            "atienden sin",
            "sin reserva",
            "sin turno",
            "se puede cancelar",
            "puedo cancelar",
            "cancelacion",
        )
        return any(marker in normalized for marker in faq_markers)

    def _is_booking_intent(self, normalized: str) -> bool:
        if self.context.slots or self.context.ambiguous_service:
            return True
        booking_markers = (
            "turno",
            "reserv",
            "agend",
            "hora",
            "corte",
            "brushing",
            "color",
            "manicura",
            "cejas",
            "perfilado",
        )
        return any(marker in normalized for marker in booking_markers)

    def _is_cancel_command(self, normalized: str) -> bool:
        if "se puede cancelar" in normalized or "puedo cancelar" in normalized:
            return False
        commands = {
            "cancelar",
            "cancela",
            "cancelalo",
            "cancelo",
            "olvidalo",
            "dejalo",
            "no quiero seguir",
        }
        return normalized in commands or "quiero cancelar" in normalized

    def _is_confirmation(self, normalized: str) -> bool:
        confirmations = {"si", "dale", "confirmo", "ok", "okay", "perfecto"}
        return normalized in confirmations or normalized.startswith("si ")

    def _is_negative(self, normalized: str) -> bool:
        negatives = {"no", "nop", "cambiar", "mejor no"}
        return normalized in negatives or normalized.startswith("no ")

    def _is_force_occupied_request(self, normalized: str) -> bool:
        force_words = ("igual", "aunque", "forza", "forzar", "ignora")
        occupied_words = ("ocupado", "ocupada", "no disponible")
        return any(word in normalized for word in force_words) and any(
            word in normalized for word in occupied_words
        )

    def _extract_service(self, normalized: str) -> str | None:
        if "brushing" in normalized:
            return "brushing"
        if "manicura" in normalized or "manos" in normalized:
            return "manicura"
        if "cejas" in normalized or "perfilado" in normalized:
            return "perfilado_cejas"
        if "coloracion" in normalized or "color" in normalized or "tinte" in normalized:
            return "coloracion"
        if "corte" in normalized:
            if "mujer" in normalized or "dama" in normalized or "femenino" in normalized:
                return "corte_mujer"
            if "hombre" in normalized or "caballero" in normalized or "masculino" in normalized:
                return "corte_hombre"
            return "ambiguous_corte"
        if self.context.ambiguous_service == "corte":
            if "mujer" in normalized or "dama" in normalized or "femenino" in normalized:
                return "corte_mujer"
            if "hombre" in normalized or "caballero" in normalized or "masculino" in normalized:
                return "corte_hombre"
        return None

    def _extract_date(self, normalized: str, now: datetime) -> date | None:
        today = now.date()
        if "manana" in normalized:
            return today + timedelta(days=1)
        if "hoy" in normalized:
            return today

        iso_match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", normalized)
        if iso_match:
            try:
                return date(
                    int(iso_match.group(1)),
                    int(iso_match.group(2)),
                    int(iso_match.group(3)),
                )
            except ValueError:
                return None

        slash_match = re.search(r"\b(\d{1,2})/(\d{1,2})\b", normalized)
        if slash_match:
            try:
                return date(
                    today.year,
                    int(slash_match.group(2)),
                    int(slash_match.group(1)),
                )
            except ValueError:
                return None

        return None

    def _extract_time(self, normalized: str) -> time | None:
        patterns = (
            r"\b(?:a las|las)\s+([01]?\d|2[0-3])(?::([0-5]\d))?\b",
            r"\b([01]?\d|2[0-3]):([0-5]\d)\b",
            r"\b([01]?\d|2[0-3])\s*(?:hs|h)\b",
        )
        for pattern in patterns:
            match = re.search(pattern, normalized)
            if match:
                hour = int(match.group(1))
                minute = int(match.group(2) or 0)
                return time(hour, minute)

        standalone = re.findall(r"(?<![\d/+:-])\b([01]?\d|2[0-3])\b(?![\d/:-])", normalized)
        if standalone:
            return time(int(standalone[-1]), 0)
        return None

    def _extract_phone(self, text: str, normalized: str) -> str | None:
        keyword_match = re.search(
            r"(?:telefono|tel|cel|whatsapp|numero)[^\d+]*(\+?\d[\d\s-]{6,}\d)",
            normalized,
        )
        if keyword_match:
            return _clean_phone(keyword_match.group(1))

        direct_match = re.search(r"\b(?:\+?598\s*)?0?9\d{7}\b", text)
        if direct_match:
            return _clean_phone(direct_match.group(0))
        return None

    def _extract_name(self, text: str) -> str | None:
        patterns = (
            r"\bsoy\s+(.+)",
            r"\bme llamo\s+(.+)",
            r"\ba nombre de\s+(.+)",
        )
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if not match:
                continue
            raw_name = re.split(
                r"\s+(?:y|,|telefono|tel|cel|whatsapp|numero)\b",
                match.group(1).strip(),
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            words = re.findall(r"[^\W\d_]+", raw_name, flags=re.UNICODE)
            if words:
                return " ".join(words).title()
        return None

    def _extract_staff(self, normalized: str) -> str | None:
        if "ana" in normalized:
            return "ana"
        if "sofia" in normalized:
            return "sofia"
        return None

    def _idempotency_key(self, request: BookingRequest) -> str:
        return "|".join(
            (
                self.config.tenant_id,
                request.customer_phone,
                request.service_type,
                request.booking_date.isoformat(),
                request.start_time.strftime("%H:%M"),
                request.staff_id,
            )
        )

    def _now(self, now: datetime | None) -> datetime:
        timezone = ZoneInfo(self.config.timezone)
        if now is None:
            return datetime.now(timezone)
        if now.tzinfo is None:
            return now.replace(tzinfo=timezone)
        return now.astimezone(timezone)

    def _response(
        self,
        *,
        intent: str,
        state: ConversationState,
        missing_fields: list[str],
        next_action: str,
        user_response: str,
        data: dict[str, Any] | None = None,
    ) -> OrchestratorResponse:
        return OrchestratorResponse(
            intent=intent,
            state=state.value,
            missing_fields=missing_fields,
            next_action=next_action,
            user_response=user_response,
            data=data or {},
        )


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.strip().lower())
    without_accents = "".join(
        char for char in decomposed if unicodedata.category(char) != "Mn"
    )
    return re.sub(r"\s+", " ", without_accents).strip()


def _clean_phone(value: str) -> str:
    value = value.strip()
    prefix = "+" if value.startswith("+") else ""
    digits = re.sub(r"\D", "", value)
    return f"{prefix}{digits}"
