"""Build a complete dataset: files per client and period, answer_key.csv, manifest.json."""

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from testdata.answer_key import Position, answer_key_rows, write_answer_key
from testdata.errors import ErrorConfig, Sides, inject
from testdata.invoices import GenConfig, generate_truth
from testdata.model import Truth
from testdata.writers.books import write_client_sheet, write_tally_register
from testdata.writers.gstr2b import write_gstr2b_json, write_gstr2b_xlsx

DATASETS_DIR = Path(__file__).parent / "datasets"


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    gen: GenConfig
    errors: ErrorConfig
    tally_variants: tuple[int, ...] = (0,)  # cycled over clients
    sheet_variants: tuple[int, ...] = (0,)
    min_client_sheets: int = 0  # force this many clients onto client-made sheets


STANDARD: dict[str, DatasetSpec] = {
    "easy": DatasetSpec(
        "easy",
        GenConfig(clients=3, invoices_per_period=80, seed=101, client_sheet_share=0.0),
        ErrorConfig(error_rate=0.05, trap_rate=0.01, seed=101),
    ),
    "realistic": DatasetSpec(
        "realistic",
        GenConfig(clients=5, invoices_per_period=120, seed=202, client_sheet_share=0.3),
        ErrorConfig(error_rate=0.15, trap_rate=0.02, seed=202),
        tally_variants=(0, 1),
        sheet_variants=(0, 1),
        min_client_sheets=1,
    ),
    "nasty": DatasetSpec(
        "nasty",
        GenConfig(
            clients=5,
            invoices_per_period=120,
            seed=303,
            client_sheet_share=0.4,
            branch_share=0.3,
            pos_mismatch_share=0.04,
        ),
        ErrorConfig(error_rate=0.35, trap_rate=0.05, every_type=True, seed=303),
        tally_variants=(2, 1),
        sheet_variants=(1, 0),
        min_client_sheets=2,
    ),
}


def _force_client_sheets(truth: Truth, n: int) -> Truth:
    have = sum(c.books_style == "client_sheet" for c in truth.clients)
    clients = list(truth.clients)
    for i, c in enumerate(clients):
        if have >= n:
            break
        if c.books_style == "tally":
            clients[i] = replace(c, books_style="client_sheet")
            have += 1
    return replace(truth, clients=clients)


def build(spec: DatasetSpec, out: Path) -> tuple[Truth, Sides]:
    truth = _force_client_sheets(generate_truth(spec.gen), spec.min_client_sheets)
    sides = inject(truth, spec.errors)
    out.mkdir(parents=True, exist_ok=True)
    positions: dict[str, Position] = {}
    manifest_clients = []

    for n, client in enumerate(truth.clients):
        files: dict[str, dict[str, str]] = {}
        for period in truth.periods:
            folder = out / client.key / period
            rel = folder.relative_to(out)
            g_recs = [
                g for g in sides.gstr2b if g.client_key == client.key and g.return_period == period
            ]
            jpath, jpos = write_gstr2b_json(client, period, g_recs, folder)
            xpath, xpos = write_gstr2b_xlsx(client, period, g_recs, folder)
            for rec in g_recs:
                sheet, row = xpos[rec.row_id]
                positions[rec.row_id] = Position(
                    file=str(rel / jpath.name),
                    json_index=jpos[rec.row_id],
                    xlsx_file=str(rel / xpath.name),
                    xlsx_sheet=sheet,
                    xlsx_row=row,
                )
            b_recs = [b for b in sides.books if b.client_key == client.key and b.period == period]
            if client.books_style == "tally":
                variant = spec.tally_variants[n % len(spec.tally_variants)]
                bpath, bpos = write_tally_register(client, period, b_recs, folder, variant=variant)
                sheet_name = "Purchase Register"
            else:
                variant = spec.sheet_variants[n % len(spec.sheet_variants)]
                bpath, bpos = write_client_sheet(
                    client, period, b_recs, folder, variant=variant, seed=spec.gen.seed
                )
                sheet_name = ""  # the client's sheet is named after the month
            for rec in b_recs:
                positions[rec.row_id] = Position(
                    file=str(rel / bpath.name),
                    json_index=None,
                    xlsx_file=str(rel / bpath.name),
                    xlsx_sheet=sheet_name,
                    xlsx_row=bpos[rec.row_id],
                )
            files[period] = {
                "gstr2b_json": str(rel / jpath.name),
                "gstr2b_xlsx": str(rel / xpath.name),
                "books": str(rel / bpath.name),
                "books_style": client.books_style,
                "books_header_variant": str(variant),
            }
        manifest_clients.append(
            {"key": client.key, "name": client.name, "gstin": client.gstin, "files": files}
        )

    write_answer_key(answer_key_rows(sides, positions), out / "answer_key.csv")
    manifest = {
        "name": spec.name,
        "periods": list(truth.periods),
        "generator": asdict(spec.gen),
        "errors": asdict(spec.errors),
        "decisions": [
            "docs/decisions/0003-gst-rates.md",
            "docs/decisions/0004-answer-key-semantics.md",
        ],
        "clients": manifest_clients,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return truth, sides


def file_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
