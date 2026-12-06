# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom

# versions.env owns the exact base reference and wheel selection; no fallback base.
ARG SYNAPSE_BASE_REF
FROM ${SYNAPSE_BASE_REF} AS production

ARG POLICY_RELEASE
ARG POLICY_WHEEL_SHA256
USER root
RUN --mount=type=bind,source=release-inputs,target=/tmp/release-inputs,readonly \
    set -eux; \
    wheel="/tmp/release-inputs/telecrypt_tc_controller-${POLICY_RELEASE}-py3-none-any.whl"; \
    printf '%s  %s\n' "${POLICY_WHEEL_SHA256}" "${wheel}" | sha256sum --strict --check -; \
    pip3 install --disable-pip-version-check --root-user-action=ignore \
      --no-cache-dir --no-index --no-deps "${wheel}"; \
    pip3 check
COPY --chown=991:991 LICENSE THIRD_PARTY_NOTICES.md /licenses/
USER 991:991
# Inherit upstream ENTRYPOINT ["/start.py"] and its empty CMD.
