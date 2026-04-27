"""Terminal demo for the salon text orchestrator."""

from __future__ import annotations

from agent.calendar.mock_calendar import MockCalendar
from agent.config import SALON_DEMO_CONFIG
from agent.orchestrator import SalonOrchestrator


def main() -> None:
    calendar = MockCalendar.with_demo_data(SALON_DEMO_CONFIG)
    orchestrator = SalonOrchestrator(calendar)

    print("Recepcionista AI Salon Aurora")
    print("Escribi 'salir', 'exit' o 'q' para terminar.")

    while True:
        try:
            message = input("Vos: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAgente: Hasta luego.")
            break

        if message.lower() in {"salir", "exit", "q"}:
            print("Agente: Hasta luego.")
            break

        response = orchestrator.handle_message(message)
        print(f"Agente: {response.user_response}")


if __name__ == "__main__":
    main()
