"""Build the OSSA web Lambda zip from this checkout and a compatible Pillow wheel."""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path, help="Pillow 12.2.0 CPython 3.12 manylinux x86_64 wheel")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.name.lower()
    if not wheel.startswith("pillow-12.2.0-cp312-cp312-manylinux") or not wheel.endswith("x86_64.whl"):
        parser.error("Use Pillow 12.2.0 for CPython 3.12 manylinux x86_64.")
    root = Path(__file__).resolve().parents[1]
    source = root / "demo_web"
    with ZipFile(args.wheel) as dependency, ZipFile(args.output, "w", ZIP_DEFLATED) as package:
        for name in ("gateway.py", "attachments.py", "index.html"):
            package.writestr(name, (source / name).read_bytes())
        package.write(root / "track_a/service_auth.py", "track_a/service_auth.py")
        for name in dependency.namelist():
            package.writestr(name, dependency.read(name))
    print(args.output.resolve())


if __name__ == "__main__":
    main()
