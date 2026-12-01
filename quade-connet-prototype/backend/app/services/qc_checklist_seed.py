"""Idempotent seeder for the standard Millwork 101 QC Checklist."""

from typing import List, Tuple
from sqlalchemy.orm import Session

from app.models.operations import QCChecklistCategory, QCChecklistItem


QC_101_CHECKLIST_SEED: List[Tuple[str, List[str]]] = [
    (
        "Arch Related",
        [
            "Verify architectural plan, elevation, and detail references match latest IFC / RFI set",
            "Confirm room name, room number, and level tags match architectural drawings",
            "Verify ADA / accessibility clearances and knee-space requirements",
            "Confirm wall blocking, backing, and structural support requirements are shown",
        ],
    ),
    (
        "Dimensions",
        [
            "Check dimensions given for all required products",
            "Verify overall length, depth, and height dimensions match plan and elevations",
            "Confirm critical field-verify (V.I.F.) dimensions and scribe allowances are marked",
            "Check toe-kick height, recessed depth, and upper cabinet mounting heights",
        ],
    ),
    (
        "Countertop",
        [
            "Verify countertop material, thickness, edge profile, and overhang dimensions",
            "Confirm backsplash and sidesplash heights, returns, and silicone joint callouts",
            "Check sink, grommet, and appliance cutout locations and dimensions",
            "Verify countertop support brackets / steel stiffeners for unsupported overhangs",
        ],
    ),
    (
        "Notes",
        [
            "Check general fabrication notes, AWI quality grade, and installation notes",
            "Verify all RFI responses and client clarifications are incorporated in notes",
            "Confirm hardware schedule notes (hinges, slides, pulls, locks) are complete",
            "Check spelling, abbreviations, and callout leader alignment across sheet",
        ],
    ),
    (
        "Material/Finish",
        [
            "Verify all finish tags (PL, WD, SS, MT, GL) match the architectural finish schedule",
            "Confirm interior cabinet body material (melamine / maple ply) and edgebanding",
            "Check exposed vs. semi-exposed finish callouts on plans and sections",
            "Verify specialty finishes (metal inlay, acoustic felt, stone) thickness and substrates",
        ],
    ),
    (
        "Equipment",
        [
            "Verify all under-counter and built-in equipment clearances and ventilation grilles",
            "Confirm electrical, data, and plumbing rough-in cutout callouts",
            "Check equipment model numbers and 'By Others / N.I.C.' designations",
        ],
    ),
    (
        "Bubbles",
        [
            "Verify all section cut bubbles, detail bubbles, and elevation callouts match target sheets",
            "Confirm revision clouds and delta triangles match the revision block",
            "Check hyperlink / cross-reference sheet numbers for zero broken references",
        ],
    ),
    (
        "Grain Direction",
        [
            "Verify vertical vs. horizontal wood veneer / laminate grain direction arrows",
            "Confirm sequence matching / book matching requirements across adjacent doors & panels",
            "Check grain continuity across drawer fronts and tall panels",
        ],
    ),
    (
        "Finished Ends",
        [
            "Verify all exposed finished ends (F.E.) are clearly called out on plans and elevations",
            "Confirm applied end panels vs. flush finished ends and reveal details",
            "Check filler widths and wall scribe strips at adjacent partitions",
        ],
    ),
    (
        "Strapping",
        [
            "Verify wall cleat / Z-clip / strapping locations and spacing for wall-hung units",
            "Confirm furring / subframe strapping behind decorative wall panelling",
            "Check fastener substrate callouts (wood stud, metal stud, CMU)",
        ],
    ),
    (
        "Graphics",
        [
            "Verify line weights, hatch patterns, and dashed hidden lines are legible at full scale",
            "Confirm door swing indicators and drawer pull placement graphics",
            "Check viewport borders, scale bars, and clean non-overlapping annotations",
        ],
    ),
    (
        "Basics",
        [
            "Verify title block (project name, project number, sheet number, date, drafter, QC)",
            "Confirm drawing scale is accurate on all plan, elevation, and section views",
            "Verify work order code, MOD number, and version set match project tracker",
        ],
    ),
]


def seed_101_checklist(db: Session) -> List[QCChecklistCategory]:
    """Ensure all 12 standard 101 Checklist categories and items exist in the DB."""
    existing_count = db.query(QCChecklistCategory).count()
    if existing_count > 0:
        return (
            db.query(QCChecklistCategory)
            .order_by(QCChecklistCategory.display_order.asc())
            .all()
        )

    categories: List[QCChecklistCategory] = []
    for cat_idx, (cat_name, item_texts) in enumerate(QC_101_CHECKLIST_SEED, start=1):
        cat = QCChecklistCategory(name=cat_name, display_order=cat_idx)
        db.add(cat)
        db.flush()
        for item_idx, text in enumerate(item_texts, start=1):
            db.add(
                QCChecklistItem(
                    category_id=cat.id,
                    item_text=text,
                    display_order=item_idx,
                )
            )
        categories.append(cat)

    db.commit()
    return (
        db.query(QCChecklistCategory)
        .order_by(QCChecklistCategory.display_order.asc())
        .all()
    )
