# Third-party notices

This image packages unmodified third-party software:

- Synapse, supplied by the official `ghcr.io/element-hq/synapse` image at the
  version and digest in `versions.env`. Upstream identifies its license as
  `AGPL-3.0-or-later OR LicenseRef-Element-Commercial`. All bundled dependencies
  remain covered by that base image's license terms and notices.
- TeleCrypt's `tc_controller`, supplied by the exact published
  `telecrypt-tc-controller` wheel selected and SHA-256 pinned in `versions.env`,
  from `TeleCrypt-io/control-plane`. Its BUSL-1.1 license and NOTICE are retained
  in the installed wheel metadata.

No Synapse source overlay, S3 storage provider or additional dependency wheels
are installed. Retain the upstream image's and wheel's notices when distributing
this image. The repository's LICENSE does not replace third-party license terms.
