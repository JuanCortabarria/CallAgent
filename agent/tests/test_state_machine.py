from __future__ import annotations

import unittest

from agent.states.machine import ConversationState, can_transition


class StateMachineTests(unittest.TestCase):
    def test_booking_happy_path_transitions_are_allowed(self) -> None:
        path = [
            ConversationState.GREETING,
            ConversationState.DISCOVER_INTENT,
            ConversationState.COLLECT_BOOKING_DATA,
            ConversationState.CHECK_AVAILABILITY,
            ConversationState.PROPOSE_SLOT,
            ConversationState.CONFIRM_SLOT_WITH_USER,
            ConversationState.CREATE_HOLD,
            ConversationState.FINAL_CONFIRM,
            ConversationState.NOTIFY_MANAGER,
            ConversationState.NOTIFY_CLIENT,
            ConversationState.END,
        ]

        for current, next_state in zip(path, path[1:]):
            self.assertTrue(can_transition(current, next_state))

    def test_cannot_confirm_without_hold_state(self) -> None:
        self.assertFalse(
            can_transition(
                ConversationState.CONFIRM_SLOT_WITH_USER,
                ConversationState.FINAL_CONFIRM,
            )
        )


if __name__ == "__main__":
    unittest.main()

