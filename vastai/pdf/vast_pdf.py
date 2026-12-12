# DEPRECATED: This file is kept for backwards compatibility.
# Please use the vastai package instead.

# vast_pdf: Library of functions to create PDF reports of various type.
# Currently only makes invoices.
import datetime
from decimal import ROUND_FLOOR, Decimal

from io import BytesIO
from pathlib import Path

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.textsplit import wordSplit
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfgen.canvas import Canvas
except ImportError as error:
    raise ImportError(
        "Vast PDF support requires compatible reportlab dependencies"
    ) from error

num_rows_first_page = 18
num_rows_subsequents_pages = 30


class Charge:
    """
    This class represents a charge line.
    """

    def __init__(
        self,
        name: str,
        quantity: float,
        rate: float,
        amount: float,
        type: str,
        last4: str,
        timestamp: float,
    ):
        """
        Charge constructor. Basically just turns a row into a Charge object.

        :param str name:
        :param float quantity:
        :param float rate:
        :param float amount:
        :param str type:
        :param str last4:
        :param float timestamp:
        """
        self.name: str = name
        # assert quantity >= 0
        self.quantity: float = quantity
        # assert rate >= 0
        self.rate: float = rate
        # assert amount >= 0
        self.amount: float = amount
        self.type = type
        self.last4 = last4
        self.timestamp = timestamp


def format_float_val_as_currency(v) -> str:
    """
    Given a float value, format it as currency. Note that the sign is backwards due to the fact that the charge_fields in
    the data that comes back are positive numbers but are written as negative on the invoice. There's also the fact
    that in our format string, if the value is actually negative it will print as "$-x.xx" instead of the correct
    "-$x.xx". I don't know if this can be fixed with format strings so we rely on this hack.

    :param float v:
    :rtype str:
    """
    if v > 0:
        return f"-${v:.2f}"
    else:
        return f"${abs(v):.2f}"


def product_row(charge_fields) -> Charge:
    """Makes a single row with charge information in it.

    :param charge_fields:
    :rtype Charge:
    """

    type = charge_fields["type"]
    is_credit = charge_fields.get("is_credit", False)
    timestamp = charge_fields["timestamp"]
    last4 = (
        charge_fields["last4"]
        if "last4" in charge_fields and charge_fields["last4"] is not None
        else " "
    )

    def credit_or_auto_billing():
        formatted = datetime.datetime.fromtimestamp(
            timestamp, tz=datetime.UTC
        ).strftime("%Y-%m-%d %H:%M")
        if is_credit:
            return "Add Credit: *" + last4 + " : " + formatted
        return "Auto-Billing: *" + last4 + " : " + formatted

    description = (
        charge_fields["description"]
        if "description" in charge_fields
        else credit_or_auto_billing()
    )  # "Add Credit: *" + last4 + ":" + str(timestamp)
    amount = float(charge_fields["amount"]) if "amount" in charge_fields else 0.0
    quantity = float(charge_fields["quantity"]) if "quantity" in charge_fields else 1.0
    rate = float(charge_fields["rate"]) if "rate" in charge_fields else amount
    return Charge(description, quantity, rate, amount, type, last4, timestamp)


def product_rows(rows_invoice) -> list[Charge]:
    """
    Maps a list of invoice dicts to a list of Charge objects using product_row function.

    :param  rows_invoice:
    :rtype typing.List[Charge]:
    """
    if rows_invoice is None:
        rows_invoice = []
    return [product_row(charges) for charges in rows_invoice]


def compute_column_sum(
    rows_invoice: list[dict], column_name: str, values_are_negative: bool = False
) -> float:
    """Sum over one of the columns in the invoice.

    :param  typing.List[typing.Dict] rows_invoice: List of rows in the invoice
    :param  str column_name: Name of column to sum over.
    :param  bool values_are_negative: are we summing values that are actually negative?
    :rtype: float
    """
    # Preserve floor-to-cents behavior without binary float dropping exact cents.
    total = Decimal(0)
    for row in rows_invoice:
        value = Decimal(str(row[column_name])).quantize(
            Decimal("0.01"), rounding=ROUND_FLOOR
        )
        total += -value if values_are_negative else value
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_FLOOR))


ITEM_WIDTH = A4[0] - 2 * 42 - 236


def _invoice_pages(rows):
    """One 20-point slot per wrapped line. Print financial cells only once."""
    pages = [[]]
    capacity = num_rows_first_page
    for charge in product_rows(rows):
        lines = []
        for line in simpleSplit(str(charge.name), "Helvetica", 10, ITEM_WIDTH):
            lines.extend(
                part for _, part in wordSplit(line, ITEM_WIDTH, "Helvetica", 10)
            )
        if not lines:
            lines = [""]
        # Keep ordinary items together. Allow a very large item to span pages.
        if pages[-1] and len(pages[-1]) + len(lines) > capacity:
            pages.append([])
            capacity = num_rows_subsequents_pages
        for index, line in enumerate(lines):
            if len(pages[-1]) == capacity:
                pages.append([])
                capacity = num_rows_subsequents_pages
            pages[-1].append((line, charge if index == 0 else None))
    return pages


def compute_pages_needed(rows_invoice: list[dict]) -> int:
    """Count the same wrapped lines used by the renderer."""
    return len(_invoice_pages(rows_invoice))


def generate_invoice(
    user_blob: dict, rows_invoice: list[dict], filter_data: dict
) -> None:
    """Render once so the preview and the requested invoice are identical."""
    data = BytesIO()
    pdf = Canvas(data, pagesize=A4)
    pdf.setTitle("Vast.ai Invoice")
    width, height = A4
    left, right = 42, width - 42
    date = datetime.date.today()
    total = format_float_val_as_currency(compute_column_sum(rows_invoice, "amount"))
    layout = _invoice_pages(rows_invoice)
    pages = len(layout)

    def label(x, y, text, space, size=10, bold=False, align_right=False):
        font = "Helvetica-Bold" if bold else "Helvetica"
        text = " ".join(str(text).splitlines())
        length = pdf.stringWidth(text, font, size)
        if length > space:
            size *= space / length
        pdf.setFont(font, size)
        draw = pdf.drawRightString if align_right else pdf.drawString
        draw(x, y, text)

    for page in range(1, pages + 1):
        first = page == 1
        logo = "vast.ai-logo.png" if first else "vast.ai-logo-50pct.png"
        logo_height = 105 if first else 53
        pdf.drawImage(
            str(Path(__file__).with_name(logo)),
            left,
            height - 24 - logo_height,
            width=72 if first else 36,
            height=logo_height,
            mask="auto",
        )
        label(right, height - 58, "Invoice", 190, 36 if first else 22, True, True)
        label(
            right,
            height - 79,
            f"# {date.year * 12 + date.month - 1}",
            150,
            13,
            False,
            True,
        )
        label(left + 105, height - 48, f"Page {page} of {pages}", 120)
        y = height - 110
        if first:
            y = height - 154
            for address, key, value in [
                ("Vast.ai Inc.", "Date", f"{date.day}/{date.month}/{date.year}"),
                ("100 Van Ness Ave.", "Payment Terms:", "Charged - Do Not Pay"),
                ("San Francisco CA 94102", "Total", total),
            ]:
                label(left, y, address, 185)
                label(right - 162, y, key, 130, 11, True, True)
                label(right, y, value, 155, 12, key == "Total", True)
                y -= 18
            y -= 12
            label(left, y, "BILL TO", 120, 10, True)
            for line in [
                user_blob["fullname"],
                user_blob["billaddress_line1"],
                user_blob["billaddress_line2"],
                f"{user_blob['billaddress_city']}, {user_blob['billaddress_zip']}",
            ]:
                y -= 15
                label(left, y, line, right - left)
            y -= 26
            label(left, y, filter_data["header_text"], right - left, 11, True)
            y -= 32
        if not rows_invoice:
            label(left, y, "NO DATA", 160, 12, True)
        else:
            for i, (description, charge) in enumerate(
                [("Item", None), *layout[page - 1]]
            ):
                pdf.setFillColorRGB(
                    *(
                        (0.04, 0.22, 0.33)
                        if i == 0
                        else (0.93, 0.95, 0.97)
                        if i % 2
                        else (1, 1, 1)
                    )
                )
                pdf.rect(left, y - 6, right - left, 20, fill=1, stroke=0)
                pdf.setFillGray(0 if i else 1)
                if i == 0:
                    cells = ("Item", "Quantity", "Rate", "Amount")
                elif charge is None:
                    cells = (description, "", "", "")
                else:
                    payment = charge.type == "payment"
                    cells = (
                        description,
                        "" if payment else f"{charge.quantity:.2f}",
                        "" if payment else format_float_val_as_currency(charge.rate),
                        format_float_val_as_currency(charge.amount),
                    )
                for j, (x, space) in enumerate(
                    [
                        (left + 5, ITEM_WIDTH),
                        (right - 164, 60),
                        (right - 87, 72),
                        (right - 5, 77),
                    ]
                ):
                    label(x, y, cells[j], space, 10, i == 0, j > 0)
                y -= 20
            if page == pages:
                label(right - 140, y - 10, "Total", 100, 12, True, True)
                label(right, y - 10, total, 135, 12, True, True)
        pdf.showPage()
    pdf.save()
    payload = data.getvalue()
    Path("latest-invoice.pdf").write_bytes(payload)
    Path(filter_data["pdf_filename"]).write_bytes(payload)
