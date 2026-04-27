from __future__ import annotations

import unittest
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from agent.calendar.mock_calendar import MockCalendar
from agent.config import SALON_DEMO_CONFIG
from agent.models import BookingRequest, ToolStatus
from agent.policies.engine import can_confirm_slot, can_create_hold


NOW = datetime(2026, 4, 25, 12, 0, tzinfo=ZoneInfo("America/Montevideo"))


def request_for(
    *,
    service_type: str = "corte_mujer",
    booking_date: date = date(2026, 4, 27),
    start_time: time = time(13, 0),
    staff_id: str = "any",
) -> BookingRequest:
    return BookingRequest(
        customer_name="Laura Perez",
        customer_phone="+59899123456",
        customer_email=None,
        service_type=service_type,
        staff_id=staff_id,
        booking_date=booking_date,
        start_time=start_time,
    )


class MockCalendarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calendar = MockCalendar.with_demo_data(SALON_DEMO_CONFIG)

    def test_valid_booking_can_be_held_and_confirmed(self) -> None:
        freebusy = self.calendar.check_freebusy(request_for(), now=NOW)
        self.assertEqual(ToolStatus.OK, freebusy.status)
        self.assertTrue(freebusy.data["available"])

        hold_policy = can_create_hold(
            freebusy_result=freebusy,
            user_confirmed=True,
        )
        self.assertEqual(ToolStatus.OK, hold_policy.status)

        hold = self.calendar.hold_slot(
            request_for(),
            idempotency_key="test-valid-booking",
            now=NOW,
        )
        self.assertEqual(ToolStatus.OK, hold.status)
        self.assertEqual("held", hold.data["status"])

        confirm_policy = can_confirm_slot(hold_result=hold, user_confirmed=True)
        self.assertEqual(ToolStatus.OK, confirm_policy.status)

        confirmed = self.calendar.confirm_slot(str(hold.data["booking_id"]), now=NOW)
        self.assertEqual(ToolStatus.OK, confirmed.status)
        self.assertEqual("confirmed", confirmed.data["status"])

    def test_occupied_slot_is_conflict(self) -> None:
        result = self.calendar.check_freebusy(
            request_for(
                service_type="coloracion",
                booking_date=date(2026, 4, 27),
                start_time=time(10, 30),
                staff_id="ana",
            ),
            now=NOW,
        )

        self.assertEqual(ToolStatus.CONFLICT, result.status)
        self.assertFalse(result.data["available"])

    def test_outside_business_hours_is_denied(self) -> None:
        result = self.calendar.check_freebusy(
            request_for(start_time=time(19, 0)),
            now=NOW,
        )

        self.assertEqual(ToolStatus.DENIED, result.status)
        self.assertEqual("outside_business_hours", result.reason_code)

    def test_sunday_is_denied(self) -> None:
        result = self.calendar.check_freebusy(
            request_for(booking_date=date(2026, 4, 26)),
            now=NOW,
        )

        self.assertEqual(ToolStatus.DENIED, result.status)
        self.assertEqual("closed_day", result.reason_code)

    def test_staff_service_mismatch_is_denied(self) -> None:
        result = self.calendar.check_freebusy(
            request_for(service_type="manicura", staff_id="ana"),
            now=NOW,
        )

        self.assertEqual(ToolStatus.DENIED, result.status)
        self.assertEqual("staff_service_mismatch", result.reason_code)

    def test_hold_is_idempotent(self) -> None:
        first = self.calendar.hold_slot(
            request_for(),
            idempotency_key="same-key",
            now=NOW,
        )
        second = self.calendar.hold_slot(
            request_for(),
            idempotency_key="same-key",
            now=NOW,
        )

        self.assertEqual(first.data["booking_id"], second.data["booking_id"])
        self.assertEqual("hold_already_exists", second.reason_code)

    def test_policy_blocks_hold_without_user_confirmation(self) -> None:
        freebusy = self.calendar.check_freebusy(request_for(), now=NOW)
        result = can_create_hold(freebusy_result=freebusy, user_confirmed=False)

        self.assertEqual(ToolStatus.DENIED, result.status)
        self.assertEqual("user_confirmation_required", result.reason_code)

    def test_confirm_without_hold_is_denied(self) -> None:
        result = self.calendar.confirm_slot("missing-hold", now=NOW)

        self.assertEqual(ToolStatus.DENIED, result.status)
        self.assertEqual("hold_not_found", result.reason_code)


if __name__ == "__main__":
    unittest.main()

