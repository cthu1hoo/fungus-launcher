# Faugus Launcher (fork)

**Fork of the original [Faugus Launcher](https://github.com/Faugus/faugus-launcher)**.

A simple and lightweight app for running Windows games using [UMU-Launcher](https://github.com/Open-Wine-Components/umu-launcher).

This fork runs all games inside a [bubblewrap](https://github.com/containers/bubblewrap) sandbox (unprivileged user namespace). The
idea is to improve privacy by preventing games from full filesystem access.

Games are only granted access to directories explicitly configured in Settings (typically it's installers if installing games
into prefix or game binaries if using portable games).

Another minor addition is improving support for NVIDIA GPU offload: instead of setting `DRI_PRIME=1` only, we also set several other
environment variables (` __NV_PRIME_RENDER_OFFLOAD`, etc.) which improves game startup time when offloading.

This also removes a very minor donation nagware dialog added by upstream, version update checks, stuff like that.

### Known issues:
- The 'stop' button won't close games/apps
- Gamescope doesn't work
- It may not use the system theme in some DEs

## Build from source
```
meson setup builddir --prefix=/opt/faugus-launcher
cd builddir
ninja
sudo ninja install
```

### Build RPM locally

```
VERSION=1.x.y tar --transform="s/^./faugus-launcher-${VERSION}/" -cvz --exclude .git -f ../faugus-launcher-${VERSION}.tar.gz .
dnf builddep -y faugus-launcher.spec
rpmbuild -bb faugus-launcher.spec --define "dist .fc43" --define "_sourcedir $(dirname $(pwd))"
```

### Dependencies:
```
meson ninja pygobject requests pillow vdf psutil imagemagick icoextract libayatana-appindicator bubblewrap
```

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
