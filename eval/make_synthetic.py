"""Draws the invented change orders in eval/synthetic/. Every name and number is made up.

The six samples hold only one approved order and no clean, fully signed one. These forms fill
that gap. The PDFs are committed, so this runs only when a form changes. It needs a
handwriting font: python eval/make_synthetic.py <font.ttf>
"""

import io
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

FOLDER = Path(__file__).parent / "synthetic"
OWNER, CONTRACTOR, ARCHITECT = "Dana Whitlock", "Reuben Ostrow", "Priya Chandran"


class Signature(NamedTuple):
    block_label: str
    signer: str
    date: str


@dataclass(frozen=True)
class Form:
    name: str
    lines: tuple[str, ...]
    signatures: tuple[Signature, ...]


STANDARD = (
    "CHANGE ORDER",
    "",
    "Project: Harlow Street Pump Station",
    "Contract No.: HS-2207          Change Order No.: 3",
    "Date: April 22, 2025          Contract Date: September 9, 2024",
    "Owner: Town of Eastmere (Dana Whitlock, Town Engineer)",
    "Contractor: Ostrow & Sons Mechanical (Reuben Ostrow, President)",
    "Architect: Chandran Design Group (Priya Chandran)",
    "Requested by: Ostrow & Sons Mechanical",
    "",
    "Description: Furnish and install a second sump pump and its control panel.",
    "",
    "Contract sum before this Change Order:            $212,400.00",
    "This Change Order will increase the contract sum by:   $8,650.00",
    "New contract sum:                                 $221,050.00",
    "The contract time is increased by 7 calendar days.",
    "",
    "Not valid until signed by the Owner, Contractor and Architect.",
)
SUBCONTRACT = (
    "SUBCONTRACT CHANGE ORDER 7A",
    "",
    "Job: Fenwick Library Annex",
    "Subcontract Agreement No. 118-04",
    "Issued: 30 June 2025",
    "General Contractor: Marlowe Builders (Dana Whitlock, Project Manager)",
    "Subcontractor: Ostrow & Sons Mechanical (Reuben Ostrow)",
    "",
    "Marlowe Builders directs the following change:",
    "Resequence the ductwork on level 2 to follow the revised ceiling plan.",
    "",
    "No change in contract price.",
    "Completion is extended by 10 days.",
    "",
    "Both parties must sign.",
)


def sign(owner: str, contractor: str, architect: str) -> tuple[Signature, ...]:
    names = (("Owner", owner), ("Contractor", contractor), ("Architect", architect))
    return tuple(Signature(label, name, "4/24/25" if name else "") for label, name in names)


FORMS = (
    Form("signed", STANDARD, sign(OWNER, CONTRACTOR, ARCHITECT)),
    Form("contractor-only", STANDARD, sign("", CONTRACTOR, "")),
    Form("wrong-box", STANDARD, sign(CONTRACTOR, "", ARCHITECT)),
    Form("unsigned", STANDARD, sign("", "", "")),
    Form(
        "subcontract",
        SUBCONTRACT,
        (
            Signature("General Contractor", OWNER, "7/1/25"),
            Signature("Subcontractor", CONTRACTOR, "7/2/25"),
        ),
    ),
)


def ink(text: str, font: Path) -> ImageReader:
    """Signatures are pictures, as in real scans, so they never appear in the text layer."""
    image = Image.new("RGBA", (900, 170), (255, 255, 255, 0))
    ImageDraw.Draw(image).text(
        (10, 20), text, font=ImageFont.truetype(str(font), 105), fill=(25, 40, 130, 255)
    )
    return ImageReader(image)


def draw(form: Form, font: Path) -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=letter, invariant=1)
    y = 730
    for number, line in enumerate(form.lines):
        canvas.setFont("Helvetica-Bold" if number == 0 else "Helvetica", 15 if number == 0 else 10)
        canvas.drawString(60, y, line)
        y -= 20
    for label, signer, date in form.signatures:
        y -= 48
        canvas.setFont("Helvetica", 9)
        canvas.line(60, y, 300, y)
        canvas.line(330, y, 430, y)
        canvas.drawString(60, y - 11, f"{label} (signature)")
        canvas.drawString(330, y - 11, "Date")
        if signer:
            canvas.drawImage(ink(signer, font), 65, y - 4, 180, 34, mask="auto")
            canvas.drawImage(ink(date, font), 335, y - 4, 180, 34, mask="auto")
    canvas.save()
    return buffer.getvalue()


def scan(pdf: Path, target: Path, dpi: int) -> None:
    """Turn a form into a picture of itself, so that it has no text layer."""
    command = ["pdftoppm", "-r", str(dpi), "-gray", "-png", str(pdf)]
    picture = subprocess.run(command, capture_output=True, check=True).stdout
    Image.open(io.BytesIO(picture)).convert("L").save(target, "PDF", resolution=dpi, quality=70)


def main() -> None:
    font = Path(sys.argv[1])
    FOLDER.mkdir(exist_ok=True)
    for form in FORMS:
        (FOLDER / f"{form.name}.pdf").write_bytes(draw(form, font))
    scan(FOLDER / "signed.pdf", FOLDER / "signed-scan.pdf", dpi=150)
    scan(FOLDER / "signed.pdf", FOLDER / "signed-blurred.pdf", dpi=38)


if __name__ == "__main__":
    main()
