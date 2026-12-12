"""Retained invoice output must work with patched dependency security floors."""

import builtins
import importlib.metadata
import importlib.util
import math
import os
import re
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest
from pypdf import PdfReader


@pytest.fixture(scope="module")
def vast_pdf():
    # Under wheel qualification the PDF extra must be installed: counting a
    # skipped case as covered would let a wheel without reportlab qualify. Let the
    # module import raise there; skip only for ordinary local runs.
    if not os.environ.get("SPARKLES_QUALIFICATION_ARTIFACTS"):
        pytest.importorskip("reportlab")
    return importlib.import_module("vastai.pdf.vast_pdf")


@pytest.mark.parametrize(
    "count,charge_amount",
    [(n, "1.25") for n in [0, 1, 18, 19, 48, 49]] + [(1, "0.58"), (19, "0.58")],
)
def test_invoice_security_dependency_compatibility(
    vast_pdf, tmp_path, monkeypatch, count, charge_amount
):
    monkeypatch.chdir(tmp_path)
    if os.environ.get("SPARKLES_QUALIFICATION_ARTIFACTS"):
        # The qualification helper certifies an installed wheel. Normal local
        # development also supports the manifest's editable source dependency.
        installed = Path(importlib.metadata.distribution("vastai").locate_file(""))
        assert Path(vast_pdf.__file__).resolve().is_relative_to(installed.resolve())
    assert importlib.metadata.version("pillow").startswith("13.")
    assert importlib.metadata.version("cryptography").startswith("51.")
    user = {
        "fullname": "QA Customer",
        "billaddress_line1": "1 Test Street",
        "billaddress_line2": "Unit 2",
        "billaddress_city": "Test City",
        "billaddress_zip": "00000",
    }
    rows = [
        {
            "type": "charge" if index % 2 == 0 else "payment",
            "timestamp": 1700000000 + index,
            "amount": charge_amount if index % 2 == 0 else "-0.25",
            "is_credit": index % 2 == 1,
            "last4": "0000",
            "description": f"Synthetic item {index}",
            "quantity": "1",
            "rate": "1.25",
        }
        for index in range(count)
    ]
    expected = sum((Decimal(row["amount"]) for row in rows), Decimal(0))
    output = tmp_path / "synthetic-invoice.pdf"
    vast_pdf.generate_invoice(
        user,
        deepcopy(rows),
        {"header_text": "Synthetic qualification only", "pdf_filename": str(output)},
    )
    pages = max(1, 1 + math.ceil(max(0, count - 18) / 30))
    assert output.read_bytes() == (tmp_path / "latest-invoice.pdf").read_bytes()
    for path in (output, tmp_path / "latest-invoice.pdf"):
        reader = PdfReader(path)
        assert len(reader.pages) == pages
        text = "\n".join(page.extract_text() for page in reader.pages)
        assert "QA Customer" in text and "Synthetic qualification only" in text
        assert all(len(page.images) >= 1 for page in reader.pages)
        if count:
            sign = "-" if expected > 0 else ""
            total = re.escape(f"{abs(expected):.2f}")
            assert re.search(r"Total\s*" + re.escape(sign) + r"\$\s*" + total, text), (
                text
            )
            assert f"Synthetic item {count - 1}" in text
        else:
            assert "NO DATA" in text
            assert "$-0.00" not in text


def test_pdf_dependency_import_error_keeps_original_cause(monkeypatch):
    original = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.startswith("reportlab"):
            raise ImportError("synthetic missing PDF dependency")
        return original(name, *args, **kwargs)

    module_spec = importlib.util.find_spec("vastai.pdf.vast_pdf")
    assert module_spec is not None and module_spec.origin is not None
    spec = importlib.util.spec_from_file_location(
        "vast_pdf_dependency_probe", module_spec.origin
    )
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", blocked)
        with pytest.raises(ImportError, match="compatible reportlab") as caught:
            spec.loader.exec_module(module)
    assert str(caught.value.__cause__) == "synthetic missing PDF dependency"


@pytest.mark.parametrize(
    "amounts,negative,expected",
    [
        (["0.58"], False, 0.58),
        (["0.585", "0.295"], False, 0.87),
        (["-0.581"], False, -0.59),
        (["0.58"], True, -0.58),
    ],
)
def test_invoice_cent_totals_preserve_floor_semantics(
    vast_pdf, amounts, negative, expected
):
    assert (
        vast_pdf.compute_column_sum(
            [{"amount": value} for value in amounts], "amount", negative
        )
        == expected
    )


@pytest.mark.parametrize(
    "value,expected", [(1.25, "-$1.25"), (-0.25, "$0.25"), (0.0, "$0.00")]
)
def test_invoice_currency_keeps_sign_attached_to_amount(vast_pdf, value, expected):
    assert vast_pdf.format_float_val_as_currency(value) == expected


@pytest.mark.parametrize("description", ["Long description " * 20, "W" * 2100])
def test_long_invoice_items_wrap_without_shrinking_or_repeating_amounts(
    vast_pdf, tmp_path, monkeypatch, description
):
    monkeypatch.chdir(tmp_path)
    user = dict(
        fullname="QA",
        billaddress_line1="Street",
        billaddress_line2="",
        billaddress_city="City",
        billaddress_zip="10000",
    )
    row = dict(type="charge", timestamp=1700000000, amount="1.25", description="Short")
    rows = [row] * 17 + [dict(row, description=description, amount="9.23", rate="1")]
    output = tmp_path / "wrapped.pdf"
    vast_pdf.generate_invoice(
        user, rows, {"header_text": "Test", "pdf_filename": str(output)}
    )
    pages = PdfReader(output).pages
    assert len(pages) == vast_pdf.compute_pages_needed(rows) >= 2
    fragments = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            assert size >= 10
            if text.startswith(("Long", "W", "description")):
                fragments.append(text.strip())

    text = "".join(page.extract_text(visitor_text=visit) for page in pages)
    assert "".join("".join(fragments).split()) == "".join(description.split())
    assert text.count("-$9.23") == 1
    assert text.count("-$30.48") == 2
