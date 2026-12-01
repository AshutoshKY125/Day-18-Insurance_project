"""Clause phrasings and boilerplate for the synthetic policy documents.

Each clause has one or more phrasings, written in the style of Indian policy wordings, so
the engine is tested against variety rather than one memorised sentence. Values are
filled in from the sample specs. Boilerplate sentences are deliberately free of the words
the rules look for, so any extra finding is a real false positive.

All companies and products are FICTIONAL.
"""

# rule_id -> list of phrasings. Placeholders: {days} {months} {hours} {pct} {max_pct}
# {amount} {cap} {age} {count}. Values may be written as words, e.g. "thirty six (36)".
ADVERSE: dict[str, list[str]] = {
    "initial_waiting_period": [
        "Expenses related to the treatment of any illness within {days} days from the first "
        "policy commencement date shall be excluded, except claims arising due to an Accident.",
        "An initial waiting period of {days} days shall apply from the date of inception of the "
        "first Policy, during which only hospitalisation arising from an Accident is admissible.",
    ],
    "ped_waiting_period": [
        "Expenses related to the treatment of a Pre-Existing Disease and its direct "
        "complications shall be excluded until the expiry of {months} months of continuous "
        "coverage after the date of inception of the first Policy with the Company.",
        "Pre-existing conditions declared in the Proposal Form and accepted by the Company "
        "shall be covered only after {months} months of continuous coverage.",
    ],
    "specific_illness_waiting_period": [
        "Expenses related to the treatment of the listed conditions, surgeries or treatments, "
        "including cataract, hernia, hydrocele, benign prostatic hypertrophy and joint "
        "replacement, shall be excluded until the expiry of {months} months of continuous "
        "coverage.",
    ],
    "maternity_waiting_period": [
        "Maternity expenses, including the cost of delivery and pre-natal care, shall be "
        "admissible only after a waiting period of {months} months from the inception of the "
        "first Policy.",
    ],
    "moratorium_period": [
        "After completion of sixty (60) months of continuous coverage, referred to as the "
        "moratorium period, no policy or claim shall be contestable on grounds of "
        "non-disclosure or misrepresentation, except on grounds of established fraud.",
    ],
    "copayment": [
        "The Insured Person shall bear {pct}% of each and every admissible claim amount as "
        "co-payment, and the liability of the Company shall be restricted to the balance.",
        "A co-payment of {pct} per cent of the admissible claim amount shall apply to every "
        "claim made under this Policy.",
    ],
    "aggregate_deductible": [
        "This Policy shall pay only those admissible medical expenses which exceed the "
        "Aggregate Deductible of Rs. {amount} in a Policy Year.",
    ],
    "room_rent_limit": [
        "Room Rent, Boarding and Nursing expenses are payable up to {pct}% of the Sum Insured "
        "per day of hospitalisation.",
        "Room charges shall be limited to {pct} percent of the Sum Insured per day, subject to "
        "a maximum of Rs. {cap} per day.",
    ],
    "proportionate_deduction": [
        "If the Insured Person is admitted in a room category with rent higher than the "
        "eligible limit, all associated medical expenses shall be payable on a proportionate "
        "deduction basis, in the ratio of the eligible room rent to the actual room rent.",
    ],
    "disease_sub_limits": [
        "Notwithstanding anything to the contrary, the liability of the Company for cataract "
        "surgery shall be limited to Rs. {amount} per eye per Policy Year.",
    ],
    "permanent_exclusions": [
        "The Company shall not be liable to make any payment for expenses attributable to "
        "cosmetic or plastic surgery, treatment for obesity or weight control, infertility, "
        "self-inflicted injury, or participation in hazardous or adventure sports.",
    ],
    "restoration_benefit": [
        "If the Sum Insured is exhausted during a Policy Year, the Company shall restore 100% "
        "of the Sum Insured once in that Policy Year for a subsequent claim for a different "
        "illness.",
    ],
    "cumulative_bonus": [
        "A Cumulative Bonus of {pct}% of the Sum Insured shall be credited for each claim-free "
        "Policy Year, subject to a maximum of {max_pct}% of the Sum Insured.",
    ],
    "renewal_age_limit": [
        "Renewal of this Policy shall not be available once the eldest Insured Person attains "
        "the age of {age} years.",
    ],
    "claim_intimation_deadline": [
        "In case of an emergency hospitalisation, the Insured Person or a representative shall "
        "intimate the Company within {hours} hours of admission.",
        "Notice shall be given in writing to the Company immediately, and in any case within "
        "{hours} hours, upon the occurrence of any accidental loss or damage.",
    ],
    "claim_documents_deadline": [
        "All claim documents shall be submitted to the Company within {days} days of the date "
        "of discharge from the hospital.",
        "The duly completed claim form and supporting documents shall be submitted within "
        "{days} days of the accident.",
    ],
    # ------------------------------------------------------------------------ motor
    "compulsory_deductible": [
        "A compulsory deductible of Rs. {amount} shall apply to each and every claim under "
        "Section I (Own Damage) of this Policy.",
    ],
    "voluntary_deductible": [
        "The Insured has opted for a voluntary deductible of Rs. {amount}, which shall be borne "
        "by the Insured in addition to the compulsory deductible for each claim.",
    ],
    "parts_depreciation": [
        "Depreciation at the rate of {pct}% shall be deducted on all parts made of rubber, "
        "nylon, plastic and fibre glass, on batteries, and on the cost of replacement of tyres "
        "and tubes.",
    ],
    "zero_dep_claim_limit": [
        "Under the Nil Depreciation add-on cover, the Company shall entertain a maximum of "
        "{count} claims during the Policy Period.",
    ],
    "ncb_forfeiture": [
        "The No Claim Bonus shall be forfeited if the Policy is not renewed within {days} days "
        "of its expiry.",
    ],
    "total_loss_threshold": [
        "Where the aggregate cost of retrieval and repair of the vehicle exceeds {pct}% of the "
        "Insured Declared Value, the vehicle shall be treated as a Constructive Total Loss.",
    ],
    "towing_limit": [
        "Towing charges for the disabled vehicle to the nearest repairer are reimbursed up to a "
        "maximum of Rs. {amount} per accident.",
    ],
    "consequential_damage_exclusion": [
        "The Company shall not be liable for any consequential loss, depreciation, wear and "
        "tear, mechanical or electrical breakdown, or damage to the engine caused by water "
        "ingress or hydrostatic lock.",
    ],
    "drunk_or_unlicensed_exclusion": [
        "No claim shall be payable if the vehicle is driven by any person under the influence "
        "of alcohol or drugs, or by a person who does not hold a valid driving licence.",
    ],
    "electrical_accessories": [
        "Electrical and electronic accessories fitted to the vehicle are covered only if "
        "declared in the Schedule and the additional premium has been paid.",
    ],
    "personal_belongings_exclusion": [
        "Loss of or damage to personal belongings kept in the vehicle is not covered under "
        "this Policy.",
    ],
}

FAVOURABLE: dict[str, list[str]] = {
    "copayment": [
        "There is no co-payment applicable under this Policy, irrespective of the age of the "
        "Insured Person.",
    ],
    "room_rent_limit": [
        "There is no capping on room rent, and the Insured Person may choose any room category "
        "in a Network Hospital.",
    ],
    "renewal_age_limit": [
        "This Policy is renewable for life, subject to timely payment of the renewal premium "
        "and absence of fraud.",
    ],
}

# A tricky sentence that mentions hours but is NOT the claim deadline the rule wants.
DISTRACTORS: dict[str, list[str]] = {
    "health": [
        "In case of a planned hospitalisation, the Company shall be informed at least 48 hours "
        "before the date of admission.",
    ],
    "motor": [],
}

BOILERPLATE: dict[str, list[str]] = {
    "health": [
        "This Policy is a contract of insurance issued by the Company to the Proposer, based on "
        "the information furnished in the Proposal Form.",
        "The Company will indemnify medically necessary expenses incurred towards "
        "hospitalisation of the Insured Person for Illness or Injury sustained during the "
        "Policy Period.",
        "Hospitalisation means admission in a Hospital designated for in-patient care for a "
        "minimum period of twenty four consecutive in-patient care hours.",
        "Day Care Treatment means a medical treatment or surgical procedure undertaken under "
        "general or local anaesthesia in a hospital or day care centre.",
        "Network Hospital means a Hospital enlisted by the Company to provide cashless facility "
        "to the Insured Person.",
        "The Sum Insured shown in the Schedule represents the maximum liability of the Company "
        "for all claims in a Policy Year.",
        "Grievances may be addressed to the Grievance Redressal Officer of the Company or to "
        "the Insurance Ombudsman.",
        "The Policyholder has a free look period of fifteen days from the date of receipt of "
        "the Policy document to review its terms and conditions.",
        "Pre-hospitalisation medical expenses incurred up to thirty days immediately before "
        "admission are covered.",
        "Post-hospitalisation medical expenses incurred up to sixty days after discharge are "
        "covered.",
        "Any amount payable under this Policy shall be paid in Indian Rupees.",
        "Ambulance charges for transfer to the nearest Hospital are covered up to the limit "
        "specified in the Schedule.",
        "Cashless facility is available only at Network Hospitals, subject to pre-authorisation "
        "by the administrator appointed by the Company.",
        "The terms and conditions of this Policy shall be governed by the laws of India.",
        "Medical Practitioner means a person who holds a valid licence from the Medical Council "
        "of any State of India.",
        "The Insured Person may port this Policy to another insurer in accordance with the "
        "applicable regulations.",
    ],
    "motor": [
        "This Policy is issued to the Insured named in the Schedule in respect of the vehicle "
        "described therein.",
        "Section I covers loss of or damage to the insured vehicle by fire, explosion, theft, "
        "riot, flood, earthquake or accidental external means.",
        "Section II covers the legal liability of the Insured for death of or bodily injury to "
        "any third party and damage to third party property arising out of the use of the vehicle.",
        "The Insured Declared Value of the vehicle is fixed on the basis of the manufacturer's "
        "listed selling price, adjusted as per the schedule of age of the vehicle.",
        "The geographical area of this Policy is India.",
        "Personal accident cover of Rs. 15,00,000 is provided to the owner-driver while driving "
        "the insured vehicle.",
        "Any dispute regarding the quantum of loss shall be referred to arbitration in "
        "accordance with the Arbitration and Conciliation Act, 1996.",
        "The vehicle shall be used only for social, domestic and pleasure purposes and for the "
        "Insured's business.",
        "Repairs may be carried out at any Network Garage on a cashless basis, subject to "
        "survey and approval by the Company.",
        "The registration certificate of the vehicle and the licence of the driver shall be "
        "produced when required by the Company.",
        "The Insured shall take all reasonable steps to safeguard the vehicle from loss or "
        "damage and to maintain it in efficient condition.",
        "In the event of theft, the Insured shall lodge a report with the police and cooperate "
        "with the Company in securing the conviction of the offender.",
        "The motor vehicle shall not be driven by any person other than an authorised driver as "
        "defined in the Schedule.",
        "This Policy and the Schedule shall be read together as one contract.",
    ],
}

# Which section each clause appears in (keys are section numbers in build.SECTIONS).
CLAUSE_SECTION: dict[str, int] = {
    "initial_waiting_period": 4,
    "ped_waiting_period": 4,
    "specific_illness_waiting_period": 4,
    "maternity_waiting_period": 4,
    "moratorium_period": 7,
    "copayment": 3,
    "aggregate_deductible": 3,
    "room_rent_limit": 3,
    "proportionate_deduction": 3,
    "disease_sub_limits": 3,
    "permanent_exclusions": 5,
    "restoration_benefit": 3,
    "cumulative_bonus": 7,
    "renewal_age_limit": 7,
    "claim_intimation_deadline": 6,
    "claim_documents_deadline": 6,
    "compulsory_deductible": 3,
    "voluntary_deductible": 3,
    "parts_depreciation": 3,
    "zero_dep_claim_limit": 3,
    "ncb_forfeiture": 7,
    "total_loss_threshold": 3,
    "towing_limit": 3,
    "consequential_damage_exclusion": 5,
    "drunk_or_unlicensed_exclusion": 5,
    "electrical_accessories": 5,
    "personal_belongings_exclusion": 5,
}
