"""Millwork Engineering & QC Estimation Engine and WBS Breakdown Generator.

Replaces Excel estimation formulas with configurable rules based on:
- Product category & product type (Type I - Type V complexity classification)
- Work Type ('2D', '3D', '3D & 2D')
- Quantity / elevation count
- Mockup requirement (+35% engineering & +25% QC mockup factor)
- Similar elevation discount (-30% when similar_elevation_ref is provided)
- Activity-level breakdown weights for Study, 3D Creation, 2D Elevation, Detail Creation,
  Plan View, Sections, Cross Sections, Elevation Drawing, Miscellaneous Editing, Hardware,
  Finish Tags, Dimensioning, Text Work, Quality Check, Hyperlink Check, 101 Checking,
  Publishing, and Upload & Communication.
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ESTIMATION_RULE_VERSION = "WBS-EXCEL-2026.1"

# Product Type -> Complexity Class (Type I through Type V) & Base Hours per unit
# Includes exact QUADE Millwork Estimation Workbook (minutes / 60, QC = 15% of Eng)
PRODUCT_TYPE_RULES: Dict[str, Dict[str, Any]] = {
    "Base & Upper Cabinets": {"classification": "Type I", "base_3d": 2.5, "base_2d": 2.0, "base_qc": 1.2},
    "Casework": {"classification": "Type II", "base_3d": 3.0, "base_2d": 2.5, "base_qc": 1.4},
    "Wall Panelling": {"classification": "Type II", "base_3d": 3.2, "base_2d": 2.8, "base_qc": 1.5},
    "Conference Table": {"classification": "Type III", "base_3d": 3.5, "base_2d": 3.0, "base_qc": 1.6},
    "Retail Display": {"classification": "Type III", "base_3d": 4.0, "base_2d": 3.5, "base_qc": 1.8},
    "Nurse Station": {"classification": "Type IV", "base_3d": 5.0, "base_2d": 4.5, "base_qc": 2.2},
    "Reception Desk": {"classification": "Type IV", "base_3d": 5.5, "base_2d": 4.5, "base_qc": 2.5},
    "Custom Millwork": {"classification": "Type V", "base_3d": 6.0, "base_2d": 5.0, "base_qc": 2.8},
    # Exact QUADE Workbook Product & Elevation Types (Study+3D / 2D in hours)
    "Casework - Mischellaneous Product - Countertops - Type I": {"classification": "Type I", "base_3d": 0.50, "base_2d": 0.80, "base_qc": 0.20},
    "Casework - Mischellaneous Product - Countertops - Type II": {"classification": "Type II", "base_3d": 0.87, "base_2d": 1.18, "base_qc": 0.31},
    "Casework - Mischellaneous Product - Countertops - Type III": {"classification": "Type III", "base_3d": 1.23, "base_2d": 1.57, "base_qc": 0.42},
    "Casework - Mischellaneous Product - Countertops - Type IV": {"classification": "Type IV", "base_3d": 1.60, "base_2d": 1.95, "base_qc": 0.53},
    "Casework - Mischellaneous Product - Countertops - Type V": {"classification": "Type V", "base_3d": 1.97, "base_2d": 2.33, "base_qc": 0.65},
    "Paneling - Trim - Sill - Custom Cabinetry - Type I": {"classification": "Type I", "base_3d": 0.87, "base_2d": 1.57, "base_qc": 0.37},
    "Paneling - Trim - Sill - Custom Cabinetry - Type II": {"classification": "Type II", "base_3d": 1.32, "base_2d": 1.95, "base_qc": 0.49},
    "Paneling - Trim - Sill - Custom Cabinetry - Type III": {"classification": "Type III", "base_3d": 1.93, "base_2d": 2.33, "base_qc": 0.64},
    "Paneling - Trim - Sill - Custom Cabinetry - Type IV": {"classification": "Type IV", "base_3d": 2.38, "base_2d": 2.70, "base_qc": 0.76},
    "Reception - Diewall - Bench - Displaycase - Type I": {"classification": "Type I", "base_3d": 1.03, "base_2d": 1.57, "base_qc": 0.39},
    "Reception - Diewall - Bench - Displaycase - Type II": {"classification": "Type II", "base_3d": 1.48, "base_2d": 2.32, "base_qc": 0.57},
    "Reception - Diewall - Bench - Displaycase - Type III": {"classification": "Type III", "base_3d": 2.10, "base_2d": 2.70, "base_qc": 0.72},
    "Reception - Diewall - Bench - Displaycase - Type IV": {"classification": "Type IV", "base_3d": 2.55, "base_2d": 3.08, "base_qc": 0.84},
    "Staircase - Complex Product - Type I": {"classification": "Type I", "base_3d": 1.32, "base_2d": 3.08, "base_qc": 0.66},
    "Staircase - Complex Product - Type II": {"classification": "Type II", "base_3d": 1.77, "base_2d": 3.45, "base_qc": 0.78},
    "Staircase - Complex Product - Type III": {"classification": "Type III", "base_3d": 2.38, "base_2d": 7.65, "base_qc": 1.50},
}


def _match_product_rule(product_type: str) -> Dict[str, Any]:
    if product_type in PRODUCT_TYPE_RULES:
        return PRODUCT_TYPE_RULES[product_type]
    low = product_type.lower()
    for key, val in PRODUCT_TYPE_RULES.items():
        if key.lower() == low:
            return val
    # Fuzzy match by family + roman numeral Type I..V
    for family, prefix in (
        ("staircase", "Staircase - Complex Product"),
        ("reception", "Reception - Diewall - Bench - Displaycase"),
        ("paneling", "Paneling - Trim - Sill - Custom Cabinetry"),
        ("casework", "Casework - Mischellaneous Product - Countertops"),
    ):
        if family in low:
            for tier in ("Type V", "Type IV", "Type III", "Type II", "Type I"):
                if tier.lower() in low and f"{prefix} - {tier}" in PRODUCT_TYPE_RULES:
                    return PRODUCT_TYPE_RULES[f"{prefix} - {tier}"]
    return PRODUCT_TYPE_RULES["Casework"]

# Canonical WBS Micro-Tasks by Work Type
# Each tuple: (task_name, category ['engineering' | 'qc'], weight_share)
WBS_3D_ENGINEERING_TASKS: List[Tuple[str, str, float]] = [
    ("Study & Documentation", "engineering", 0.22),
    ("3D Creation", "engineering", 0.50),
    ("Hardware", "engineering", 0.14),
    ("Miscellaneous Editing", "engineering", 0.14),
]

WBS_2D_ENGINEERING_TASKS: List[Tuple[str, str, float]] = [
    ("2D Elevation Creation", "engineering", 0.20),
    ("Plan View", "engineering", 0.12),
    ("Sections", "engineering", 0.12),
    ("Cross Sections", "engineering", 0.10),
    ("Detail Creation", "engineering", 0.14),
    ("Elevation Drawing", "engineering", 0.10),
    ("Finish Tags", "engineering", 0.07),
    ("Dimensioning", "engineering", 0.09),
    ("Text Work", "engineering", 0.06),
]

WBS_QC_TASKS: List[Tuple[str, str, float]] = [
    ("Quality Check", "qc", 0.40),
    ("101 Checking", "qc", 0.25),
    ("Hyperlink Check", "qc", 0.15),
    ("Publishing", "qc", 0.10),
    ("Upload & Communication", "qc", 0.10),
]


def normalize_work_type(raw_work_type: Optional[str]) -> str:
    val = (raw_work_type or "3D & 2D").strip().upper()
    if "3D" in val and "2D" in val:
        return "3D & 2D"
    if "3D" in val:
        return "3D"
    if "2D" in val:
        return "2D"
    # Legacy work type names ("New Drawing", "Shop Drawing", "Revision", etc.) default to full "3D & 2D"
    return "3D & 2D"


def calculate_estimate(
    product_type: Optional[str],
    quantity: int = 1,
    work_type: Optional[str] = "3D & 2D",
    is_mockup: bool = False,
    similar_elevation_ref: Optional[str] = None,
) -> Tuple[float, float, List[Dict[str, Any]], Dict[str, Any]]:
    """Calculate (engineering_hours, qc_hours, breakdown_specs, snapshot_dict) from workbook rules."""
    ptype = (product_type or "Casework").strip()
    rule = _match_product_rule(ptype)
    qty = max(int(quantity or 1), 1)
    norm_wtype = normalize_work_type(work_type)

    base_3d = float(rule["base_3d"])
    base_2d = float(rule["base_2d"])
    base_qc = float(rule["base_qc"])

    if norm_wtype == "3D":
        raw_eng = base_3d * qty
        raw_qc = base_qc * 0.65 * qty
        eng_templates = list(WBS_3D_ENGINEERING_TASKS)
    elif norm_wtype == "2D":
        raw_eng = base_2d * qty
        raw_qc = base_qc * 0.75 * qty
        eng_templates = list(WBS_2D_ENGINEERING_TASKS)
    else:
        # '3D & 2D' combined workflow
        raw_eng = (base_3d + base_2d) * qty
        raw_qc = base_qc * 1.25 * qty
        # Combine 3D and 2D tasks and normalize their weights to sum to 1.0
        combined = [(n, c, w * 0.45) for (n, c, w) in WBS_3D_ENGINEERING_TASKS] + [
            (n, c, w * 0.55) for (n, c, w) in WBS_2D_ENGINEERING_TASKS
        ]
        eng_templates = combined

    mockup_multiplier_eng = 1.35 if is_mockup else 1.0
    mockup_multiplier_qc = 1.25 if is_mockup else 1.0
    similar_discount = 0.70 if (similar_elevation_ref and similar_elevation_ref.strip()) else 1.0

    eng_hours = round(raw_eng * mockup_multiplier_eng * similar_discount, 2)
    qc_hours = round(raw_qc * mockup_multiplier_qc * similar_discount, 2)

    breakdown_items: List[Dict[str, Any]] = []
    seq = 1
    for task_name, category, weight in eng_templates:
        item_hrs = max(round(eng_hours * weight, 2), 0.25)
        breakdown_items.append(
            {
                "sequence_order": seq,
                "category": category,
                "task_name": task_name,
                "estimated_hours": item_hrs,
            }
        )
        seq += 1

    for task_name, category, weight in WBS_QC_TASKS:
        item_hrs = max(round(qc_hours * weight, 2), 0.15)
        breakdown_items.append(
            {
                "sequence_order": seq,
                "category": category,
                "task_name": task_name,
                "estimated_hours": item_hrs,
            }
        )
        seq += 1

    # Re-sum rounded breakdown items so parent totals match micro-tasks exactly
    final_eng_hours = round(
        sum(b["estimated_hours"] for b in breakdown_items if b["category"] == "engineering"), 2
    )
    final_qc_hours = round(
        sum(b["estimated_hours"] for b in breakdown_items if b["category"] == "qc"), 2
    )

    snapshot = {
        "rule_version": ESTIMATION_RULE_VERSION,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "product_type": ptype,
            "classification": rule["classification"],
            "quantity": qty,
            "work_type": norm_wtype,
            "is_mockup": bool(is_mockup),
            "similar_elevation_ref": similar_elevation_ref or None,
        },
        "outputs": {
            "eng_estimated_hours": final_eng_hours,
            "qc_estimated_hours": final_qc_hours,
            "total_estimated_hours": round(final_eng_hours + final_qc_hours, 2),
            "breakdown_count": len(breakdown_items),
        },
    }

    return final_eng_hours, final_qc_hours, breakdown_items, snapshot


def serialize_snapshot(snapshot: Dict[str, Any]) -> str:
    return json.dumps(snapshot)
