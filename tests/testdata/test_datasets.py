"""The committed standard datasets: complete, consistent with their answer keys, and
covering every error and trap type in `nasty`."""

import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from app.importers import gstr2b_fields as F
from app.recon.status import MatchStatus
from testdata.__main__ import main
from testdata.answer_key import read_answer_key
from testdata.dataset import DATASETS_DIR, STANDARD
from testdata.errors import ErrorType, TrapType


def _key(name: str) -> list[dict[str, str]]:
    return read_answer_key(DATASETS_DIR / name / "answer_key.csv")


def _json_docs(path: Path) -> list[dict]:
    root = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)[F.ROOT_DATA]
    docs = []
    for section, list_key in (
        (F.SECTION_B2B, F.INVOICES),
        (F.SECTION_B2BA, F.INVOICES),
        (F.SECTION_CDNR, F.NOTES),
    ):
        for block in root[F.DOCDATA].get(section, []):
            for doc in block[list_key]:
                docs.append({**doc, F.SUPPLIER_GSTIN: block[F.SUPPLIER_GSTIN]})
    return docs


@pytest.mark.parametrize("name", STANDARD)
def test_answer_key_accounts_for_every_document_in_every_file(name: str) -> None:
    """The 1.5 'Done when' check, against the files on disk."""
    root = DATASETS_DIR / name
    rows = _key(name)
    by_file: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_file[r["file"]].append(r)
    manifest = json.loads((root / "manifest.json").read_text())
    expected_files = {
        f[kind] for c in manifest["clients"] for f in c["files"].values()
        for kind in ("gstr2b_json", "books")
    }  # fmt: skip
    assert set(by_file) <= expected_files

    for rel in sorted(expected_files):
        keyed = by_file.get(rel, [])
        if rel.endswith(".json"):
            docs = _json_docs(root / rel)
            assert sorted(int(r["json_index"]) for r in keyed) == list(range(1, len(docs) + 1))
            for r in keyed:
                doc = docs[int(r["json_index"]) - 1]
                number = doc.get(F.INVOICE_NUMBER) or doc[F.NOTE_NUMBER]
                assert (doc[F.SUPPLIER_GSTIN], number) == (r["supplier_gstin"], r["invoice_number"])
                assert doc[F.VALUE] == Decimal(r["total"])
        else:
            ws = openpyxl.load_workbook(root / rel).active
            keyed_rows = {int(r["xlsx_row"]): r for r in keyed}
            for row in range(1, ws.max_row + 1):
                values = [c.value for c in ws[row]]
                gstin_like = [v for v in values if isinstance(v, str) and len(v) == 15
                              and v[:2].isdigit()]  # fmt: skip
                if row in keyed_rows:
                    assert keyed_rows[row]["invoice_number"] in values
                else:  # header, title, blank and total rows only
                    assert not gstin_like or row < 5, (rel, row, values)


@pytest.mark.parametrize("name", STANDARD)
def test_partners_exist_and_point_back(name: str) -> None:
    rows = {r["row_id"]: r for r in _key(name)}
    for r in rows.values():
        if r["expected_partner"]:
            partner = rows[r["expected_partner"]]
            assert partner["expected_partner"] == r["row_id"]
            assert partner["side"] != r["side"]


def test_nasty_has_every_error_and_trap_type_and_messy_books() -> None:
    rows = _key("nasty")
    assert {r["error_type"] for r in rows} >= set(ErrorType)
    assert {r["trap"] for r in rows} >= set(TrapType)
    assert {r["expected_status"] for r in rows} >= set(MatchStatus)
    manifest = json.loads((DATASETS_DIR / "nasty" / "manifest.json").read_text())
    styles = Counter(f["books_style"] for c in manifest["clients"] for f in c["files"].values())
    assert styles["client_sheet"] >= 2
    assert {f["books_header_variant"] for c in manifest["clients"]
            for f in c["files"].values() if f["books_style"] == "tally"} >= {"2"}  # fmt: skip


@pytest.mark.parametrize(("name", "rate"), [("easy", 0.05), ("realistic", 0.15), ("nasty", 0.35)])
def test_error_rates_roughly_as_specified(name: str, rate: float) -> None:
    rows = _key(name)
    docs = {r["uid"] for r in rows if not r["trap"]}
    errored = {r["uid"] for r in rows if r["error_type"]}
    share = len(errored) / len(docs)
    assert rate * 0.6 < share < rate * 1.4, share


def test_every_dataset_covers_two_consecutive_periods() -> None:
    for name in STANDARD:
        periods = {r["period"] for r in _key(name)}
        assert periods == {"202509", "202510"}


def test_cli_generate_custom_dataset(tmp_path: Path) -> None:
    code = main(["generate", "--clients", "2", "--invoices", "30", "--error-rate", "0.2",
                 "--seed", "5", "--every-type", "--out", str(tmp_path)])  # fmt: skip
    assert code == 0
    out = tmp_path / "custom"
    assert (out / "answer_key.csv").exists() and (out / "manifest.json").exists()
    assert len(list(out.rglob("GSTR2B_*.json"))) == 4
