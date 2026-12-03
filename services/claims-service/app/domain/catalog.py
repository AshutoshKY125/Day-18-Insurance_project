"""What a claim must contain: claim types, their form fields and their proof documents.

This is the single source of truth for the claim form. The frontend draws the form from
``GET /claims/requirements``, and the server validates submitted details against the same
specs, so the two can never drift apart.

The lists follow what Indian insurers typically ask for (IRDAI claim-settlement practice):
discharge summary + final bill + payment receipts for health reimbursement; repair estimate,
driving licence and registration certificate for own-damage motor claims; an FIR for theft.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

FieldKind = Literal["text", "textarea", "date", "select", "boolean"]


class ClaimType(StrEnum):
    HEALTH_HOSPITALISATION = "health_hospitalisation"
    MOTOR_ACCIDENT = "motor_accident"
    MOTOR_THEFT = "motor_theft"


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: FieldKind
    required: bool = True
    hint: str = ""
    options: tuple[tuple[str, str], ...] = ()
    max_length: int = 200


@dataclass(frozen=True)
class DocSpec:
    key: str
    label: str
    hint: str


@dataclass(frozen=True)
class ClaimTypeSpec:
    type: ClaimType
    label: str
    description: str
    categories: tuple[str, ...]  # policy categories this claim type applies to
    fields: tuple[FieldSpec, ...]
    required_documents: tuple[str, ...]
    optional_documents: tuple[str, ...] = field(default=())


DOCUMENT_TYPES: dict[str, DocSpec] = {
    d.key: d
    for d in (
        DocSpec(
            "discharge_summary",
            "Discharge summary",
            "Signed by the hospital: diagnosis, dates, treatment.",
        ),
        DocSpec(
            "hospital_bill", "Final hospital bill", "Itemised final bill with the bill number."
        ),
        DocSpec("payment_receipt", "Payment receipts", "Receipts for what you paid the hospital."),
        DocSpec("investigation_report", "Investigation reports", "Lab tests, X-ray, scans."),
        DocSpec("prescription", "Doctor's prescription", "Advice for admission or medicines."),
        DocSpec("pharmacy_bill", "Pharmacy bills", "Medicines bought outside the hospital."),
        DocSpec(
            "repair_estimate",
            "Repair estimate or invoice",
            "From the garage, with parts and labour.",
        ),
        DocSpec("driving_licence", "Driving licence", "Of the person driving at the time."),
        DocSpec(
            "registration_certificate", "Registration certificate (RC)", "Of the insured vehicle."
        ),
        DocSpec(
            "damage_photos", "Damage photos (as PDF)", "Photos of the damage, saved as one PDF."
        ),
        DocSpec("fir", "FIR copy", "First Information Report from the police."),
        DocSpec(
            "police_final_report", "Police final / non-traceable report", "For theft, if issued."
        ),
        DocSpec("survey_report", "Surveyor report", "If a surveyor inspected the vehicle."),
        DocSpec("id_proof", "ID proof", "Aadhaar, PAN or passport of the claimant."),
        DocSpec("other", "Other document", "Anything else that supports the claim."),
    )
}

YES_NO = (("no", "No"), ("yes", "Yes"))

CLAIM_TYPES: dict[ClaimType, ClaimTypeSpec] = {
    ClaimType.HEALTH_HOSPITALISATION: ClaimTypeSpec(
        type=ClaimType.HEALTH_HOSPITALISATION,
        label="Hospitalisation (reimbursement)",
        description="You paid the hospital and want the insurer to reimburse you.",
        categories=("health",),
        fields=(
            FieldSpec("patient_name", "Patient's full name", "text"),
            FieldSpec(
                "patient_relationship",
                "Patient's relationship to the policyholder",
                "select",
                options=(
                    ("self", "Self"),
                    ("spouse", "Spouse"),
                    ("child", "Child"),
                    ("parent", "Parent"),
                ),
            ),
            FieldSpec("hospital_name", "Hospital name", "text"),
            FieldSpec("hospital_city", "Hospital city", "text"),
            FieldSpec(
                "network_hospital",
                "Is it a network hospital of your insurer?",
                "select",
                options=(("yes", "Yes"), ("no", "No"), ("not_sure", "Not sure")),
            ),
            FieldSpec("admission_date", "Date of admission", "date"),
            FieldSpec("discharge_date", "Date of discharge", "date"),
            FieldSpec("diagnosis", "Diagnosis (as on the discharge summary)", "text"),
            FieldSpec(
                "cause",
                "Cause of hospitalisation",
                "select",
                options=(
                    ("illness", "Illness"),
                    ("accident", "Accident / injury"),
                    ("maternity", "Maternity"),
                ),
            ),
            FieldSpec(
                "treatment_type",
                "Treatment",
                "select",
                options=(
                    ("medical", "Medical management"),
                    ("surgical", "Surgery"),
                    ("day_care", "Day-care procedure"),
                ),
            ),
            FieldSpec(
                "pre_existing_condition",
                "Was this condition known before the policy started?",
                "select",
                hint="Declare honestly: non-disclosure is a common reason claims are rejected.",
                options=(("no", "No"), ("yes", "Yes"), ("not_sure", "Not sure")),
            ),
            FieldSpec("doctor_name", "Treating doctor", "text", required=False),
            FieldSpec(
                "other_insurance",
                "Is any part claimed from another insurer?",
                "select",
                options=YES_NO,
            ),
        ),
        required_documents=("discharge_summary", "hospital_bill", "payment_receipt"),
        optional_documents=(
            "investigation_report",
            "prescription",
            "pharmacy_bill",
            "id_proof",
            "other",
        ),
    ),
    ClaimType.MOTOR_ACCIDENT: ClaimTypeSpec(
        type=ClaimType.MOTOR_ACCIDENT,
        label="Accident damage to my vehicle",
        description="Own damage to the insured car or bike in an accident.",
        categories=("motor_car", "motor_bike"),
        fields=(
            FieldSpec("place_of_incident", "Where did it happen?", "text"),
            FieldSpec(
                "time_of_incident", "Approximate time (HH:MM)", "text", required=False, max_length=5
            ),
            FieldSpec("vehicle_registration", "Vehicle registration number", "text", max_length=12),
            FieldSpec("driver_name", "Who was driving?", "text"),
            FieldSpec(
                "driver_licence_valid",
                "Did the driver hold a valid licence?",
                "select",
                options=YES_NO,
            ),
            FieldSpec(
                "third_party_involved",
                "Was another vehicle, person or property involved?",
                "select",
                options=YES_NO,
            ),
            FieldSpec("police_informed", "Were the police informed?", "select", options=YES_NO),
            FieldSpec("fir_number", "FIR number (if any)", "text", required=False, max_length=40),
            FieldSpec("garage_name", "Garage name", "text"),
            FieldSpec("garage_city", "Garage city", "text"),
            FieldSpec("damage_description", "What was damaged?", "textarea", max_length=1000),
        ),
        required_documents=("repair_estimate", "driving_licence", "registration_certificate"),
        optional_documents=("damage_photos", "fir", "survey_report", "id_proof", "other"),
    ),
    ClaimType.MOTOR_THEFT: ClaimTypeSpec(
        type=ClaimType.MOTOR_THEFT,
        label="Theft of my vehicle",
        description="The insured car or bike was stolen.",
        categories=("motor_car", "motor_bike"),
        fields=(
            FieldSpec("place_of_incident", "Where was it parked?", "text"),
            FieldSpec("vehicle_registration", "Vehicle registration number", "text", max_length=12),
            FieldSpec("last_seen", "When did you last see it? (date and time)", "text"),
            FieldSpec("fir_number", "FIR number", "text", max_length=40),
            FieldSpec("fir_date", "Date the FIR was filed", "date"),
            FieldSpec(
                "keys_available",
                "Do you have all the original keys?",
                "select",
                options=(("all", "Yes, all keys"), ("some", "Some keys"), ("none", "No keys")),
            ),
        ),
        required_documents=("fir", "registration_certificate"),
        optional_documents=("police_final_report", "driving_licence", "id_proof", "other"),
    ),
}

MIN_DESCRIPTION_CHARS = 50


def spec_for(claim_type: str) -> ClaimTypeSpec:
    return CLAIM_TYPES[ClaimType(claim_type)]
