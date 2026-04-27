"""Demo salon configuration from README.md."""

from __future__ import annotations

from datetime import time

from agent.models import DayHours, SalonConfig, Service, StaffMember


SALON_DEMO_CONFIG = SalonConfig(
    tenant_id="salon_demo",
    business_name="Salon Aurora",
    timezone="America/Montevideo",
    services={
        "corte_mujer": Service("corte_mujer", "Corte de mujer", 45, "UYU 1200"),
        "corte_hombre": Service("corte_hombre", "Corte de hombre", 30, "UYU 800"),
        "brushing": Service("brushing", "Brushing", 45, "UYU 1000"),
        "coloracion": Service("coloracion", "Coloracion", 120, "desde UYU 2800"),
        "manicura": Service("manicura", "Manicura", 60, "UYU 1300"),
        "perfilado_cejas": Service(
            "perfilado_cejas",
            "Perfilado de cejas",
            30,
            "UYU 700",
        ),
    },
    staff={
        "ana": StaffMember(
            "ana",
            "Ana",
            ("corte_mujer", "corte_hombre", "brushing", "coloracion"),
        ),
        "sofia": StaffMember("sofia", "Sofia", ("manicura", "perfilado_cejas")),
    },
    weekly_hours={
        0: DayHours(time(9, 0), time(19, 0)),
        1: DayHours(time(9, 0), time(19, 0)),
        2: DayHours(time(9, 0), time(19, 0)),
        3: DayHours(time(9, 0), time(19, 0)),
        4: DayHours(time(9, 0), time(19, 0)),
        5: DayHours(time(10, 0), time(16, 0)),
        6: None,
    },
    buffer_minutes=10,
    min_advance_hours=2,
    max_advance_days=30,
    hold_minutes=5,
)

