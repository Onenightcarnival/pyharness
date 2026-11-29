from __future__ import annotations

# What the launcher and the harness inside a profile's environment agree on. The two are separate installations and
# may be of different versions: a change here is a change of the contract between them.

KERNEL = "pyxis-harness"  # distribution a profile's project depends on: the harness
KERNEL_SOURCE_ENV = "PYH_KERNEL_SOURCE"  # checkout the harness is installed from, in place of the index

CLI_MODULE = "pyxis_harness.cli"  # python -m: every command of the harness
WORKER_MODULE = "pyxis_harness.worker"  # python -m: one generation
PREFLIGHT_MODULE = "pyxis_harness.preflight"  # python -m: boot without serving; exit 0 when it boots

BUNDLE_GROUP = "pyxis_harness.bundles"  # entry-point group of bundles

RESTART_EXIT_CODE = 75  # worker: start the next generation
BOOT_FAILURE_EXIT_CODE = 3  # worker: the generation did not boot

ENV_READY = ".pyxis-harness-ready"  # file in an environment: it is completely built
