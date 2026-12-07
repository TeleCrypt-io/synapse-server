# TeleCrypt Synapse server container

The image contains unmodified stock upstream Synapse plus the published
`telecrypt-tc-controller` wheel. `versions.env` is the authoritative selection for
its exact upstream image digest, wheel release and wheel SHA-256. No Synapse fork,
S3 provider, dependency replacements or custom entrypoint are installed.

GitHub Actions validates pull requests and builds pushes to `main`. Publication
requires a matching annotated tag at the current `main` commit. The owning
workflow builds once, verifies the base provenance, tests the final image, then
publishes that exact tested image and an immutable GitHub Release with a digest
JSON asset. Local builds are engineering checks only; deployment hosts pull the
published image through Salt.

Update `versions.env`, run the checks, commit and push to `main`, and wait for CI.
Then push the matching annotated tag. The existing tag convention drops the
Synapse patch component: Synapse `1.166.0` and revision `1` produce `1.166-tc1`.
The workflow verifies the wheel SHA-256 during preparation and again inside the
network-disabled build, installs it with `--no-deps --no-index`, checks package
versions and retired modules, runs the installed wheel's real stock ModuleApi
behavioral suite, and starts Synapse with the deployment's two-file config form.

## Runtime contract and Step 2e deployment changes

The image runs as `991:991` and inherits upstream `ENTRYPOINT ["/start.py"]` with
no CMD. With no arguments the launcher uses its default `run` mode and reads
`/data/homeserver.yaml`. Explicit Synapse options require the `run` prefix.

For `infra-salt`'s current Quadlet, change only its Exec argument prefix:

```ini
Exec=run -c /homeserver.yaml -c /secrets.json
```

The stock launcher then executes Python's `synapse.app.homeserver`, preserving
both config paths, enabling upstream jemalloc when available, and passing signals
directly to Synapse. There is no entrypoint override or staging cleanup.

Change the module selection in `homeserver.yaml` to `tc_controller.TcController`.
Keep `cashier_internal_url` and the existing `CASHIER_SYNAPSE_TOKEN` environment
file. Do not supply other services' credentials. Remove
`pending_deletion_journal_path` from `modules[].config` in `homeserver.yaml`;
controller deletion recovery now uses Synapse's persisted redaction events at
startup and nightly, with no separate journal or cursor file. Missed post-deletion
Cashier notifications recover through Janitor's full media-inventory reconciliation.
Provision `/staging/tmp` if retaining the
Quadlet's `TMPDIR=/staging/tmp`: the image no longer creates staging directories.
Keep persistent `/media` and `media_storage_providers: []`. No fork or S3
provider configuration is needed. Deployment selection and these Salt changes
belong to Step 2e; this repository does not change hosts.

## Engineering checks

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 .github/validate_versions.py versions.env
for test_file in .github/test_*.py; do python3 "$test_file" || exit; done
python3 .github/prepare_inputs.py --output release-inputs
set -a
. ./versions.env
set +a
podman build --format=docker --network=none --no-cache --layers=false \
  --build-arg "SYNAPSE_BASE_REF=ghcr.io/element-hq/synapse:v${SYNAPSE_VERSION}@${SYNAPSE_BASE_DIGEST}" \
  --build-arg "POLICY_RELEASE=$POLICY_RELEASE" \
  --build-arg "POLICY_WHEEL_SHA256=$POLICY_WHEEL_SHA256" \
  -t localhost/step2c-synapse-test .
podman run --rm --network none \
  -v "$PWD/.github/image_smoke.py:/tmp/image_smoke.py:ro" \
  -e "EXPECTED_SYNAPSE_VERSION=$SYNAPSE_VERSION" \
  -e "EXPECTED_POLICY_RELEASE=$POLICY_RELEASE" \
  --entrypoint python localhost/step2c-synapse-test /tmp/image_smoke.py
podman run --rm --network none --entrypoint python \
  localhost/step2c-synapse-test -m tc_controller.test_tc_controller
python3 .github/startup_smoke.py podman localhost/step2c-synapse-test
podman rmi localhost/step2c-synapse-test
rm -rf release-inputs .engineering
```

Remove any newly pulled unused base image and task-owned build cache afterward;
leave pre-existing images, containers, volumes and credentials intact.

See `LICENSE` and `THIRD_PARTY_NOTICES.md` for licensing.
