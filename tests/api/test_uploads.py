"""Upload API: import batches, supersession, identical-file no-op, the books mapping flow,
rejections, and firm isolation. Runs as the non-owner app role (RLS applies); counts are
read with the owner role so RLS can't hide anything from the assertions."""

import json
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, text

from app.core.config import get_settings
from app.db import models as m
from testdata.dataset import DATASETS_DIR
from tests.conftest import SeededFirm, login

pytestmark = pytest.mark.db

NASTY = DATASETS_DIR / "nasty"
MANIFEST = json.loads((NASTY / "manifest.json").read_text())
CLIENTS = {c["key"]: c for c in MANIFEST["clients"]}


def _dataset_client(client: TestClient, headers: dict, key: str) -> str:
    c = CLIENTS[key]
    resp = client.post("/clients", headers=headers, json={"name": c["name"], "gstin": c["gstin"]})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _upload(
    client: TestClient, headers: dict, client_id: str, period: str, path: Path, file_type: str
) -> httpx.Response:
    return client.post(
        f"/clients/{client_id}/periods/{period}/uploads",
        headers=headers,
        files={"file": (path.name, path.read_bytes())},
        data={"file_type": file_type},
    )


def _file(key: str, period: str, kind: str) -> Path:
    return NASTY / CLIENTS[key]["files"][period][kind]


def _count(engine: Engine, sql: str, **params: object) -> int:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def _active_2b_rows(engine: Engine, client_id: str) -> int:
    return _count(
        engine,
        "SELECT count(*) FROM gstr2b_invoices i JOIN import_batches b "
        "ON b.id = i.batch_id WHERE b.is_active AND i.client_id = :c",
        c=client_id,
    )


@pytest.fixture
def headers(client: TestClient, firm_a: SeededFirm) -> dict:
    return login(client, firm_a.email)


def test_2b_upload_imports_and_same_file_again_is_a_no_op(
    client: TestClient, headers: dict, clean_db: Engine
) -> None:
    cid = _dataset_client(client, headers, "C1")
    path = _file("C1", "202509", "gstr2b_json")
    first = _upload(client, headers, cid, "202509", path, "gstr2b")
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["status"] == "imported" and body["superseded_batch_id"] is None
    loaded = body["report"]["rows_loaded"]
    assert loaded > 0 and _active_2b_rows(clean_db, cid) == loaded

    again = _upload(client, headers, cid, "202509", path, "gstr2b")
    assert again.status_code == 200
    assert (again.json()["status"], again.json()["batch_id"]) == ("unchanged", body["batch_id"])
    assert _active_2b_rows(clean_db, cid) == loaded
    assert _count(clean_db, "SELECT count(*) FROM import_batches WHERE client_id = :c", c=cid) == 1
    assert _count(clean_db, "SELECT count(*) FROM documents WHERE client_id = :c", c=cid) == 1
    # The original file is kept, addressed by its hash.
    doc_key = _count(clean_db, "SELECT storage_key FROM documents WHERE client_id = :c", c=cid)
    stored = Path(get_settings().storage_dir) / str(doc_key)
    assert stored.read_bytes() == path.read_bytes()


def test_reupload_supersedes_without_doubling_and_keeps_the_audit_trail(
    client: TestClient, headers: dict, clean_db: Engine, firm_a: SeededFirm
) -> None:
    cid = _dataset_client(client, headers, "C1")
    first = _upload(
        client, headers, cid, "202509", _file("C1", "202509", "gstr2b_json"), "gstr2b"
    ).json()
    loaded = first["report"]["rows_loaded"]

    # A reviewer acts on a row of the first batch (Phase 4 does this through the API).
    with clean_db.begin() as conn:
        row_id = conn.execute(
            text("SELECT id FROM gstr2b_invoices WHERE batch_id = :b ORDER BY id LIMIT 1"),
            {"b": first["batch_id"]},
        ).scalar_one()
        result_id = conn.execute(
            insert(m.MatchResult)
            .values(
                firm_id=firm_a.firm_id,
                client_id=cid,
                gstr2b_invoice_id=row_id,
                match_status="missing_in_books",
                review_state="accepted",
                gstr2b_period="202509",
            )
            .returning(m.MatchResult.id)
        ).scalar_one()
        conn.execute(
            insert(m.AuditLog).values(
                firm_id=firm_a.firm_id,
                user_id=firm_a.user_id,
                entity_type="match_result",
                entity_id=str(result_id),
                action="review",
                old_review_state="unreviewed",
                new_review_state="accepted",
            )
        )

    # The same 2B, downloaded again as Excel: different bytes, same documents.
    second = _upload(client, headers, cid, "202509", _file("C1", "202509", "gstr2b_xlsx"), "gstr2b")
    assert second.status_code == 201, second.text
    body = second.json()
    assert body["superseded_batch_id"] == first["batch_id"]
    assert _active_2b_rows(clean_db, cid) == loaded  # never doubled
    assert (
        _count(clean_db, "SELECT count(*) FROM gstr2b_invoices WHERE client_id = :c", c=cid)
        == 2 * loaded
    )  # old rows kept
    # The review and its audit entry still point at a real row.
    assert (
        _count(
            clean_db,
            "SELECT count(*) FROM match_results r JOIN gstr2b_invoices i "
            "ON i.id = r.gstr2b_invoice_id WHERE r.id = :r",
            r=result_id,
        )
        == 1
    )
    assert (
        _count(
            clean_db,
            "SELECT count(*) FROM audit_log WHERE entity_id = :e AND action = 'review'",
            e=str(result_id),
        )
        == 1
    )
    assert (
        _count(
            clean_db,
            "SELECT count(*) FROM audit_log WHERE entity_id = :e AND action = 'supersede'",
            e=first["batch_id"],
        )
        == 1
    )

    batches = client.get(f"/clients/{cid}/periods/202509/uploads", headers=headers).json()
    assert [(b["id"], b["is_active"]) for b in batches] == [
        (body["batch_id"], True),
        (first["batch_id"], False),
    ]
    assert batches[1]["superseded_by"] == body["batch_id"]


def test_books_need_one_mapping_confirmation_then_map_by_themselves(
    client: TestClient, headers: dict, clean_db: Engine
) -> None:
    cid = _dataset_client(client, headers, "C1")  # a client-made sheet
    first = _upload(client, headers, cid, "202509", _file("C1", "202509", "books"), "books")
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["status"] == "needs_mapping" and body["batch_id"] is None
    proposal = body["proposal"]
    assert proposal["suggested_date_order"] == "dmy"
    assert (
        _count(clean_db, "SELECT count(*) FROM purchase_invoices WHERE client_id = :c", c=cid) == 0
    )

    confirm = client.post(
        f"/clients/{cid}/periods/202509/uploads/{body['document_id']}/mapping",
        headers=headers,
        json={"date_order": "dmy"},
    )
    assert confirm.status_code == 201, confirm.text
    report = confirm.json()["report"]
    stored = _count(clean_db, "SELECT count(*) FROM purchase_invoices WHERE client_id = :c", c=cid)
    assert stored == report["rows_loaded"]
    held = _count(
        clean_db, "SELECT count(*) FROM purchase_invoices WHERE client_id = :c AND held_back", c=cid
    )
    assert held == len(report["excluded_positions"]) == report["counts"].get("invalid_gstin", 0)
    assert (
        _count(
            clean_db,
            "SELECT count(*) FROM purchase_invoices WHERE client_id = :c "
            "AND held_back AND import_issues ? 'invalid_gstin' "
            "AND supplier_gstin_raw IS NOT NULL",
            c=cid,
        )
        == held
    )
    assert (
        _count(
            clean_db,
            "SELECT count(DISTINCT source) FROM purchase_invoices "
            "WHERE client_id = :c AND source = 'client_sheet'",
            c=cid,
        )
        == 1
    )

    # Next month, same layout: imported straight away with the saved mapping.
    nxt = _upload(client, headers, cid, "202510", _file("C1", "202510", "books"), "books")
    assert nxt.status_code == 201, nxt.text
    assert nxt.json()["status"] == "imported"


def test_books_mapping_must_answer_every_unknown_header(client: TestClient, headers: dict) -> None:
    cid = _dataset_client(client, headers, "C5")  # Tally export with a bare "Type" column
    body = _upload(client, headers, cid, "202509", _file("C5", "202509", "books"), "books").json()
    assert [u["header"] for u in body["proposal"]["unmapped"]] == ["Type"]
    url = f"/clients/{cid}/periods/202509/uploads/{body['document_id']}/mapping"
    bad = client.post(url, headers=headers, json={"date_order": "dmy"})
    assert bad.status_code == 422
    assert "Type" in bad.json()["detail"]["problems"][0]
    ok = client.post(
        url, headers=headers, json={"date_order": "dmy", "assign": {"Type": "voucher_type"}}
    )
    assert ok.status_code == 201, ok.text


def test_2b_for_another_client_is_rejected_and_nothing_changes(
    client: TestClient, headers: dict, clean_db: Engine
) -> None:
    cid = _dataset_client(client, headers, "C1")
    resp = _upload(client, headers, cid, "202509", _file("C2", "202509", "gstr2b_json"), "gstr2b")
    assert resp.status_code == 422
    body = resp.json()
    assert body["status"] == "rejected" and body["batch_id"] is None
    assert [i["code"] for i in body["report"]["issues"] if i["position"] is None] == [
        "wrong_recipient"
    ]
    assert _count(clean_db, "SELECT count(*) FROM import_batches WHERE client_id = :c", c=cid) == 0

    wrong_period = _upload(
        client, headers, cid, "202510", _file("C1", "202509", "gstr2b_json"), "gstr2b"
    )
    assert wrong_period.status_code == 422


def test_unsupported_too_large_and_bad_period(
    client: TestClient, headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = _dataset_client(client, headers, "C1")
    url = f"/clients/{cid}/periods/202509/uploads"
    csv = client.post(
        url, headers=headers, files={"file": ("a.csv", b"a,b\n1,2\n")}, data={"file_type": "books"}
    )
    assert csv.status_code == 415
    json_books = client.post(
        url, headers=headers, files={"file": ("a.json", b"{}")}, data={"file_type": "books"}
    )
    assert json_books.status_code == 415
    assert (
        client.post(
            f"/clients/{cid}/periods/202513/uploads",
            headers=headers,
            files={"file": ("a.json", b"{}")},
            data={"file_type": "gstr2b"},
        ).status_code
        == 422
    )
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10)
    big = _upload(client, headers, cid, "202509", _file("C1", "202509", "gstr2b_json"), "gstr2b")
    assert big.status_code == 413


def test_firm_b_cannot_touch_firm_a_uploads(
    client: TestClient, headers: dict, firm_b: SeededFirm, clean_db: Engine
) -> None:
    cid = _dataset_client(client, headers, "C1")
    imported = _upload(
        client, headers, cid, "202509", _file("C1", "202509", "gstr2b_json"), "gstr2b"
    ).json()
    pending = _upload(
        client, headers, cid, "202509", _file("C1", "202509", "books"), "books"
    ).json()
    b = login(client, firm_b.email)
    base = f"/clients/{cid}/periods/202509/uploads"
    assert (
        _upload(
            client, b, cid, "202509", _file("C1", "202509", "gstr2b_xlsx"), "gstr2b"
        ).status_code
        == 404
    )
    assert client.get(base, headers=b).status_code == 404
    assert client.get(f"{base}/{imported['batch_id']}/report", headers=b).status_code == 404
    assert (
        client.post(
            f"{base}/{pending['document_id']}/mapping", headers=b, json={"date_order": "dmy"}
        ).status_code
        == 404
    )
    # Firm B's own client can't be used to reach Firm A's document either.
    own = f"/clients/{firm_b.client_id}/periods/202509/uploads/{pending['document_id']}/mapping"
    assert client.post(own, headers=b, json={"date_order": "dmy"}).status_code == 404
    assert _count(clean_db, "SELECT count(*) FROM import_batches WHERE client_id = :c", c=cid) == 1
    # Firm A still sees its report.
    report = client.get(f"{base}/{imported['batch_id']}/report", headers=headers)
    assert report.status_code == 200 and report.json()["rows_loaded"] > 0


def test_unknown_client_is_404(client: TestClient, headers: dict) -> None:
    resp = client.get(f"/clients/{uuid.uuid4()}/periods/202509/uploads", headers=headers)
    assert resp.status_code == 404


PARSE_ERRORS = {"invalid_value", "unreadable_file"}


def test_phase_2_gate_every_standard_file_imports_through_the_api(
    client: TestClient, headers: dict, clean_db: Engine
) -> None:
    """Phase 2 'done when': all three datasets import with zero parse errors, and every
    invalid row shows up in the validation report (and is held back from matching)."""
    from testdata.answer_key import read_answer_key
    from testdata.dataset import STANDARD

    for name in STANDARD:
        root = DATASETS_DIR / name
        manifest = json.loads((root / "manifest.json").read_text())
        typos = {
            (r["file"], int(r["xlsx_row"]))
            for r in read_answer_key(root / "answer_key.csv")
            if r["import_flag"] == "invalid_gstin"
        }
        for c in manifest["clients"]:
            resp = client.post(
                "/clients",
                headers=headers,
                json={"name": f"{name} {c['name']}", "gstin": c["gstin"]},
            )
            cid = resp.json()["id"]
            for period, files in sorted(c["files"].items()):
                g = _upload(client, headers, cid, period, root / files["gstr2b_json"], "gstr2b")
                assert g.status_code == 201, (name, c["key"], period, g.text)
                b = _upload(client, headers, cid, period, root / files["books"], "books")
                if b.status_code == 202:
                    unmapped = {
                        u["header"]: "voucher_type" for u in b.json()["proposal"]["unmapped"]
                    }
                    b = client.post(
                        f"/clients/{cid}/periods/{period}/uploads/{b.json()['document_id']}/mapping",
                        headers=headers,
                        json={"date_order": "dmy", "assign": unmapped},
                    )
                assert b.status_code == 201, (name, c["key"], period, b.text)
                for report in (g.json()["report"], b.json()["report"]):
                    assert not PARSE_ERRORS & set(report["counts"]), report["counts"]
                expected = {row for f, row in typos if f == files["books"]}
                assert set(b.json()["report"]["excluded_positions"]) == expected
