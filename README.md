# Faugus Launcher (fork)

**Fork of the original [Faugus Launcher](https://github.com/Faugus/faugus-launcher)**.

A simple and lightweight app for running Windows games using [UMU-Launcher](https://github.com/Open-Wine-Components/umu-launcher).

This fork runs all games inside a [bubblewrap](https://github.com/containers/bubblewrap) sandbox (unprivileged user namespace). The
idea is to improve privacy by preventing games from full filesystem access.

Games are only granted access to directories explicitly configured in Settings (typically it's installers if installing games
into prefix or game binaries if using portable games).

Another minor addition is improving support for NVIDIA GPU offload: instead of setting `DRI_PRIME=1` only, we also set several other
environment variables (` __NV_PRIME_RENDER_OFFLOAD`, etc.) which improves game startup time when offloading.

This also removes a bunch of (subjectively) niche, half-baked and/or badly designed features, reducing scope creep and
bringing the application back to its description (i.e. a simple and lightweight app):

- Store launcher installers (Epic, Battle.net, Ubisoft Connect, EA App, Rockstar);
- Steam library integration (`steam_setup.py` module deleted) - Steam is a launcher on its own;
- Proton-Cachyos hardcoding;
- Lossless Scaling (proprietary paid application) / LSFG-VK integration;
- Flatpak support (all `IS_FLATPAK` branches collapsed to native);
- Run at startup / system tray icon / close on game launch;
- MangoHud / GameMode checkboxes;
- Add App batch launcher (two-step `.bat` generation for secondary executables);
- Minor nagware dialogs;
- HDR / WOW64 experimental checkboxes;
- Default prefix location / prefix tools (Winetricks, Winecfg, Run) / hidraw toggle;
- Global `PROTON_ENABLE_WAYLAND` toggle;

### Known issues:
- The 'stop' button won't close games/apps
- Gamescope doesn't work
- It may not use the system theme in some DEs

### Dependencies:
```
meson ninja pygobject requests pillow vdf psutil imagemagick icoextract bubblewrap
```

## Build from source

```sh
meson setup builddir --prefix=$(pwd)/build
meson install -C builddir

./build/bin/faugus-launcher
```

## Run via Meson development mode

The difference is that any changes in source files will be applied without explicit building step.

```sh
meson setup builddir --prefix=$(pwd)/build

# this will open a shell
meson devenv -C builddir

# inside the shell
python3 ./faugus-launcher

```

### Build RPM locally

```sh
export VERSION=1.2.3
export DIST=.fc43 # note dot before 43

sudo dnf install rpm-build rpmdevtools redhat-rpm-config git
sudo dnf builddep faugus-launcher.spec

mkdir -p ~/rpmbuild/SOURCES

git archive --format=tar.gz --prefix=faugus-launcher-${VERSION}/ -o ~/rpmbuild/SOURCES/faugus-launcher-${VERSION}.tar.gz HEAD

rpmbuild -bb faugus-launcher.spec --define "dist $DIST" --define "pkg_version $VERSION" --define "ci_pipeline_iid 1" --define "ci_commit_short_sha abcdef"
```

Resulting RPM will be written into `~/rpmbuild/RPMS/noarch`.


# Information
### Default prefixes location
```
~/.config/faugus-launcher/prefixes/
```

### Runners location
```
~/.local/share/Steam/compatibilitytools.d/
```

### Shortcut locations
For Desktop Environments that support icons on the Desktop
```
~/Desktop/
```
For Application Launchers
```
~/.local/share/applications/
```
