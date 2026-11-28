"""python -m testdata generate | standard | check"""

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from testdata.dataset import DATASETS_DIR, STANDARD, DatasetSpec, build, file_hashes
from testdata.errors import ErrorConfig
from testdata.invoices import GenConfig


def _generate(args: argparse.Namespace) -> int:
    spec = DatasetSpec(
        name=args.name,
        gen=GenConfig(clients=args.clients, invoices_per_period=args.invoices, seed=args.seed),
        errors=ErrorConfig(error_rate=args.error_rate, seed=args.seed, every_type=args.every_type),
        tally_variants=(0, 1, 2),
        sheet_variants=(0, 1),
    )
    out = Path(args.out) / args.name
    if out.exists():
        shutil.rmtree(out)
    truth, sides = build(spec, out)
    print(f"{out}: {len(truth.clients)} clients, {len(sides.books)} book rows, "
          f"{len(sides.gstr2b)} 2B rows")  # fmt: skip
    return 0


def _standard(args: argparse.Namespace) -> int:
    root = Path(args.out)
    for name, spec in STANDARD.items():
        out = root / name
        if out.exists():
            shutil.rmtree(out)
        build(spec, out)
        print(f"wrote {out}")
    return 0


def _check(args: argparse.Namespace) -> int:
    """Regenerate the standard datasets and compare byte-for-byte with the committed ones."""
    root = Path(args.out)
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for name, spec in STANDARD.items():
            build(spec, Path(tmp) / name)
            fresh, committed = file_hashes(Path(tmp) / name), file_hashes(root / name)
            if fresh == committed:
                print(f"{name}: OK ({len(fresh)} files identical)")
                continue
            failed = True
            for path in sorted(set(fresh) | set(committed)):
                if fresh.get(path) != committed.get(path):
                    print(f"{name}: DIFFERS {path}")
    if failed:
        print("Regenerate with: python -m testdata standard", file=sys.stderr)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m testdata")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate a custom dataset")
    gen.add_argument("--clients", type=int, default=5)
    gen.add_argument("--invoices", type=int, default=200, help="per client per period")
    gen.add_argument("--error-rate", type=float, default=0.15)
    gen.add_argument("--seed", type=int, default=42)
    gen.add_argument("--every-type", action="store_true", help="plant every error and trap")
    gen.add_argument("--name", default="custom")
    gen.add_argument("--out", default="private_data/generated")
    gen.set_defaults(func=_generate)

    std = sub.add_parser("standard", help="regenerate easy / realistic / nasty")
    std.add_argument("--out", default=str(DATASETS_DIR))
    std.set_defaults(func=_standard)

    chk = sub.add_parser("check", help="verify committed datasets are reproducible")
    chk.add_argument("--out", default=str(DATASETS_DIR))
    chk.set_defaults(func=_check)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
