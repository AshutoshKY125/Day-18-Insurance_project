"""Fixed vocabularies with plain-language labels (shown to users instead of jargon)."""

from enum import StrEnum


class Category(StrEnum):
    HEALTH = "health"
    MOTOR_CAR = "motor_car"
    MOTOR_BIKE = "motor_bike"
    TERM_LIFE = "term_life"

    @property
    def is_motor(self) -> bool:
        return self in (Category.MOTOR_CAR, Category.MOTOR_BIKE)


class InsurerKind(StrEnum):
    GENERAL = "general"  # may sell health + motor (IRDAI "general insurer")
    HEALTH = "health"  # standalone health insurer: health only
    LIFE = "life"  # life insurer: term/life only


class PlanType(StrEnum):
    # health
    INDIVIDUAL = "individual"
    FAMILY_FLOATER = "family_floater"
    SENIOR_CITIZEN = "senior_citizen"
    # motor
    COMPREHENSIVE = "comprehensive"
    THIRD_PARTY = "third_party"
    OWN_DAMAGE = "own_damage"
    # term life
    LEVEL_TERM = "level_term"
    RETURN_OF_PREMIUM = "return_of_premium"


class RoomRent(StrEnum):
    NO_LIMIT = "no_limit"
    SINGLE_PRIVATE_ROOM = "single_private_room"
    ONE_PERCENT_OF_SI = "one_percent_of_si"


class MotorAddon(StrEnum):
    ZERO_DEPRECIATION = "zero_depreciation"
    ENGINE_PROTECTION = "engine_protection"
    CONSUMABLES = "consumables"
    ROADSIDE_ASSISTANCE = "roadside_assistance"


class TermRider(StrEnum):
    CRITICAL_ILLNESS = "critical_illness"
    ACCIDENTAL_DEATH = "accidental_death"
    WAIVER_OF_PREMIUM = "waiver_of_premium"


class PayoutOption(StrEnum):
    LUMP_SUM = "lump_sum"
    MONTHLY_INCOME = "monthly_income"
    LUMP_SUM_PLUS_INCOME = "lump_sum_plus_income"


CATEGORY_LABELS: dict[Category, tuple[str, str]] = {
    Category.HEALTH: (
        "Health insurance",
        "Pays hospital bills for illness or injury, usually cashless at network hospitals.",
    ),
    Category.MOTOR_CAR: (
        "Car insurance",
        "Third-party cover is required by law; comprehensive also repairs your own car.",
    ),
    Category.MOTOR_BIKE: (
        "Two-wheeler insurance",
        "Third-party cover is required by law; comprehensive also repairs your own bike.",
    ),
    Category.TERM_LIFE: (
        "Term life insurance",
        "Pays your family a fixed amount if you die during the policy term. Pure protection.",
    ),
}

PLAN_TYPES: dict[Category, tuple[PlanType, ...]] = {
    Category.HEALTH: (PlanType.INDIVIDUAL, PlanType.FAMILY_FLOATER, PlanType.SENIOR_CITIZEN),
    Category.MOTOR_CAR: (PlanType.COMPREHENSIVE, PlanType.THIRD_PARTY, PlanType.OWN_DAMAGE),
    Category.MOTOR_BIKE: (PlanType.COMPREHENSIVE, PlanType.THIRD_PARTY, PlanType.OWN_DAMAGE),
    Category.TERM_LIFE: (PlanType.LEVEL_TERM, PlanType.RETURN_OF_PREMIUM),
}

PLAN_TYPE_LABELS: dict[PlanType, str] = {
    PlanType.INDIVIDUAL: "Individual",
    PlanType.FAMILY_FLOATER: "Family floater (one cover shared by the family)",
    PlanType.SENIOR_CITIZEN: "Senior citizen (60+)",
    PlanType.COMPREHENSIVE: "Comprehensive (third-party + own damage)",
    PlanType.THIRD_PARTY: "Third-party only (legal minimum)",
    PlanType.OWN_DAMAGE: "Own damage only (needs a separate third-party policy)",
    PlanType.LEVEL_TERM: "Level term (pure protection)",
    PlanType.RETURN_OF_PREMIUM: "Return of premium (premiums refunded if you survive the term)",
}

ROOM_RENT_LABELS: dict[RoomRent, str] = {
    RoomRent.NO_LIMIT: "Any room, no limit",
    RoomRent.SINGLE_PRIVATE_ROOM: "Single private room",
    RoomRent.ONE_PERCENT_OF_SI: "Capped at 1% of cover per day",
}

ADDON_LABELS: dict[MotorAddon, str] = {
    MotorAddon.ZERO_DEPRECIATION: "Zero depreciation (full value of replaced parts)",
    MotorAddon.ENGINE_PROTECTION: "Engine protection (water/oil damage to engine)",
    MotorAddon.CONSUMABLES: "Consumables (nuts, bolts, oil, coolant)",
    MotorAddon.ROADSIDE_ASSISTANCE: "24x7 roadside assistance",
}

RIDER_LABELS: dict[TermRider, str] = {
    TermRider.CRITICAL_ILLNESS: "Critical illness",
    TermRider.ACCIDENTAL_DEATH: "Accidental death benefit",
    TermRider.WAIVER_OF_PREMIUM: "Waiver of premium",
}

PAYOUT_LABELS: dict[PayoutOption, str] = {
    PayoutOption.LUMP_SUM: "Lump sum",
    PayoutOption.MONTHLY_INCOME: "Monthly income",
    PayoutOption.LUMP_SUM_PLUS_INCOME: "Lump sum + monthly income",
}
