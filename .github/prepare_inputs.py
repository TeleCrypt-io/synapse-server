#!/usr/bin/env python3
"""Download the sole non-base image input and verify its reviewed hash."""

import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen

from validate_versions import load_versions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    values = load_versions(Path("versions.env"))
    wheel = f"telecrypt_tc_controller-{values['POLICY_RELEASE']}-py3-none-any.whl"
    url = f"https://github.com/TeleCrypt-io/control-plane/releases/download/{values['POLICY_RELEASE']}/{wheel}"
    args.output.mkdir(parents=True, exist_ok=True)
    with urlopen(url, timeout=60) as response:
        data = response.read()
    actual = hashlib.sha256(data).hexdigest()
    if actual != values["POLICY_WHEEL_SHA256"]:
        raise SystemExit(f"wheel SHA-256 mismatch: expected {values['POLICY_WHEEL_SHA256']}, got {actual}")
    (args.output / wheel).write_bytes(data)
    print(f"Verified {wheel}: {actual}")


if __name__ == "__main__":
    main()
