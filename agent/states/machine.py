"""Finite state machine for the textual salon MVP."""

from __future__ import annotations

from enum import Enum


class ConversationState(str, Enum):
    GREETING = "greeting"
    DISCOVER_INTENT = "discover_intent"
    ANSWER_FAQ = "answer_faq"
    COLLECT_BOOKING_DATA = "collect_booking_data"
    CHECK_AVAILABILITY = "check_availability"
    PROPOSE_SLOT = "propose_slot"
    CONFIRM_SLOT_WITH_USER = "confirm_slot_with_user"
    CREATE_HOLD = "create_hold"
    FINAL_CONFIRM = "final_confirm"
    NOTIFY_MANAGER = "notify_manager"
    NOTIFY_CLIENT = "notify_client"
    FALLBACK_HUMAN = "fallback_human"
    END = "end"


ALLOWED_TRANSITIONS: dict[ConversationState, set[ConversationState]] = {
    ConversationState.GREETING: {ConversationState.DISCOVER_INTENT},
    ConversationState.DISCOVER_INTENT: {
        ConversationState.ANSWER_FAQ,
        ConversationState.COLLECT_BOOKING_DATA,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.ANSWER_FAQ: {
        ConversationState.DISCOVER_INTENT,
        ConversationState.END,
    },
    ConversationState.COLLECT_BOOKING_DATA: {
        ConversationState.COLLECT_BOOKING_DATA,
        ConversationState.CHECK_AVAILABILITY,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.CHECK_AVAILABILITY: {
        ConversationState.PROPOSE_SLOT,
        ConversationState.COLLECT_BOOKING_DATA,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.PROPOSE_SLOT: {
        ConversationState.CONFIRM_SLOT_WITH_USER,
        ConversationState.COLLECT_BOOKING_DATA,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.CONFIRM_SLOT_WITH_USER: {
        ConversationState.CREATE_HOLD,
        ConversationState.COLLECT_BOOKING_DATA,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.CREATE_HOLD: {
        ConversationState.FINAL_CONFIRM,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.FINAL_CONFIRM: {
        ConversationState.NOTIFY_MANAGER,
        ConversationState.FALLBACK_HUMAN,
    },
    ConversationState.NOTIFY_MANAGER: {
        ConversationState.NOTIFY_CLIENT,
        ConversationState.END,
    },
    ConversationState.NOTIFY_CLIENT: {ConversationState.END},
    ConversationState.FALLBACK_HUMAN: {ConversationState.END},
    ConversationState.END: set(),
}


def can_transition(
    current: ConversationState,
    next_state: ConversationState,
) -> bool:
    return next_state in ALLOWED_TRANSITIONS[current]

