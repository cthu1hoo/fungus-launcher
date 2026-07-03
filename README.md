# Fungus Launcher 🍄

**Fork of the original [Faugus Launcher](https://github.com/Faugus/faugus-launcher)**.

A simple and lightweight app for running Windows games using [UMU-Launcher](https://github.com/Open-Wine-Components/umu-launcher).

This fork runs all games inside an air-gapped (`--unshare-net`) [bubblewrap](https://github.com/containers/bubblewrap) sandbox
(unprivileged user namespace). The idea is to improve privacy by preventing games from full filesystem and network access.

Games are only granted access to directories explicitly configured in Settings (typically it's installers if installing games
into prefix or game binaries if using portable games), their own Wine prefix, and a minimal list of required infrastructural directories.

Another minor addition is improving support for NVIDIA GPU offload: instead of setting `DRI_PRIME=1` only, we also set several other
environment variables (` __NV_PRIME_RENDER_OFFLOAD`, etc.) which improves game startup time when offloading.

This also removes a bunch of (subjectively) niche, half-baked and/or badly designed features, reducing scope creep and bringing
the application back to its description (i.e. a simple and lightweight game launcher using UMU / Proton, nothing else).

## Screenshots

![ui](screenshots/ui.png)

![settings](screenshots/settings.png)

### Dependencies:
```
meson ninja pygobject requests pillow psutil icoextract bubblewrap
```

## Build from source

```sh
meson setup builddir --prefix=$(pwd)/build
meson install -C builddir

./build/bin/fungus-launcher
```

### Build and install RPM locally

See [scripts/build_test_rpm.sh](scripts/build_test_rpm.sh).
