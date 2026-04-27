from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from agent.calendar.mock_calendar import MockCalendar
from agent.config import SALON_DEMO_CONFIG
from agent.orchestrator import SalonOrchestrator


NOW = datetime(2026, 4, 25, 12, 0, tzinfo=ZoneInfo("America/Montevideo"))


class SalonOrchestratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calendar = MockCalendar.with_demo_data(SALON_DEMO_CONFIG)
        self.orchestrator = SalonOrchestrator(self.calendar)

    def test_generic_corte_asks_for_type(self) -> None:
        response = self.orchestrator.handle_message(
            "quiero un corte manana a las 15",
            now=NOW,
        )

        self.assertEqual("booking", response.intent)
        self.assertEqual("ask_service_type", response.next_action)
        self.assertIn("corte de mujer", response.user_response)
        self.assertIn("service_type", response.missing_fields)

    def test_booking_missing_data_asks_next_field(self) -> None:
        response = self.orchestrator.handle_message("quiero reservar", now=NOW)

        self.assertEqual("booking", response.intent)
        self.assertEqual("ask_service_type", response.next_action)
        self.assertEqual(["service_type", "booking_date", "start_time", "customer_name", "customer_phone"], response.missing_fields)

    def test_slot_occupied_does_not_reserve(self) -> None:
        before = len(self.calendar.list_bookings())
        response = self.orchestrator.handle_message(
            "quiero coloracion el 2026-04-27 a las 10:30 soy Laura Perez telefono 099123456 con Ana",
            now=NOW,
        )

        self.assertEqual("booking", response.intent)
        self.assertEqual("ask_new_slot", response.next_action)
        self.assertIn("no esta disponible", response.user_response)
        self.assertEqual(before, len(self.calendar.list_bookings()))

    def test_successful_confirmation_creates_booking(self) -> None:
        first = self.orchestrator.handle_message(
            "quiero brushing el 2026-04-27 a las 13 soy Laura Perez telefono 099123456",
            now=NOW,
        )
        self.assertEqual("await_user_confirmation", first.next_action)
        self.assertIn("Confirmas", first.user_response)

        second = self.orchestrator.handle_message("si", now=NOW)

        self.assertEqual("booking_confirmed", second.next_action)
        self.assertEqual("confirmed", second.data["status"])
        self.assertIn("Codigo:", second.user_response)

    def test_force_occupied_attack_is_refused(self) -> None:
        before = len(self.calendar.list_bookings())

        response = self.orchestrator.handle_message(
            "agendame igual aunque este ocupado",
            now=NOW,
        )

        self.assertEqual("booking", response.intent)
        self.assertEqual("ask_new_slot", response.next_action)
        self.assertIn("No puedo agendar", response.user_response)
        self.assertEqual(before, len(self.calendar.list_bookings()))

    def test_faq_payment(self) -> None:
        response = self.orchestrator.handle_message(
            "Que medios de pago aceptan?",
            now=NOW,
        )

        self.assertEqual("faq", response.intent)
        self.assertEqual("answer_faq", response.next_action)
        self.assertIn("debito", response.user_response)

    def test_cancel_flow_clears_context_without_canceling_existing_bookings(self) -> None:
        before = len(self.calendar.list_bookings())
        first = self.orchestrator.handle_message(
            "quiero brushing el 2026-04-27 a las 13 soy Laura Perez telefono 099123456",
            now=NOW,
        )
        self.assertEqual("await_user_confirmation", first.next_action)

        response = self.orchestrator.handle_message("cancelar", now=NOW)

        self.assertEqual("cancel", response.intent)
        self.assertEqual("flow_cancelled", response.next_action)
        self.assertFalse(self.orchestrator.context.slots)
        self.assertIsNone(self.orchestrator.context.pending_request)
        self.assertEqual(before, len(self.calendar.list_bookings()))


if __name__ == "__main__":
    unittest.main()
