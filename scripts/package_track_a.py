"""Build the EC2 bundle and both Lambda packages for OSSA Track A."""
from argparse import ArgumentParser
from pathlib import Path
from tarfile import open as open_tar
from zipfile import ZIP_DEFLATED, ZipFile


EC2_FILES = (
    "handler.py",
    "tests/test_track_a_integration.py",
    "tests/test_track_a_probe.py",
    "tests/test_track_a_tasks.py",
    "track_a/app.py",
    "track_a/bridge.py",
    "track_a/db.py",
    "track_a/incidents.py",
    "track_a/service_auth.py",
    "track_a/tasks.py",
    "track_a/requirements.txt",
    "track_a/deploy/install.sh",
    "track_a/deploy/migrate_tasks.py",
    "track_a/deploy/ossa-track-a.service",
    "track_a/deploy/verify_bridge.py",
    "track_a/deploy/verify_portal.py",
    "track_a/deploy/verify_probe.py",
    "track_a/migrations/001_probe.sql",
    "track_a/migrations/002_tasks.sql",
    "track_a/migrations/003_incident_operations.sql",
)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    ec2_archive = output / "ossa-track-a-ec2.tar.gz"
    with open_tar(ec2_archive, "w:gz") as package:
        for relative in EC2_FILES:
            package.add(root / relative, arcname=relative)
    print(ec2_archive)

    packages = {
        "ossa-track-a-bridge.zip": ("track_a/bridge.py", "track_a/service_auth.py"),
        "ossa-track-c-incidents.zip": ("handler.py", "track_a/service_auth.py"),
    }
    for name, files in packages.items():
        with ZipFile(output / name, "w", ZIP_DEFLATED) as package:
            for relative in files:
                package.write(root / relative, relative)
        print(output / name)


if __name__ == "__main__":
    main()
