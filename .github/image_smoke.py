#!/usr/bin/env python3
"""Check the installed stock Synapse and sole added wheel inside the image."""

import importlib.metadata as metadata
import importlib.util
import os
from pathlib import Path

import synapse
from synapse.module_api import ModuleApi
from tc_controller import TcController

expected = os.environ["EXPECTED_SYNAPSE_VERSION"]
assert synapse.__version__ == metadata.version("matrix-synapse") == expected
assert metadata.version("telecrypt-tc-controller") == os.environ["EXPECTED_POLICY_RELEASE"]
assert TcController.__module__ == "tc_controller"
assert ModuleApi.__module__ == "synapse.module_api"
for name in ("tier_controller", "s3_storage_provider"):
    assert importlib.util.find_spec(name) is None, name
for name in ("telecrypt-tier-controller", "synapse-s3-storage-provider"):
    try:
        metadata.distribution(name)
    except metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError(f"Unexpected installed distribution: {name}")
for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
    assert (Path("/licenses") / name).stat().st_size
assert not Path("/telecrypt-synapse-entrypoint").exists()
assert not Path("/tmp/release-inputs").exists()
print(f"Stock Synapse {expected}; tc_controller {metadata.version('telecrypt-tc-controller')}; retired modules absent")
