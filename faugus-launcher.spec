Name:           faugus-launcher
version:        %{pkg_version}
release:        %{ci_pipeline_iid}.%{ci_commit_short_sha}%{?dist}
Summary:        A simple and lightweight app for running Windows games using UMU-Launcher

License:        MIT
URL:            https://gitlab.fakecake.org/git/faugus-launcher.git
Source0:        https://gitlab.fakecake.org/git/faugus-launcher/-/archive/master/%{name}-%{version}.tar.gz
# Source0:        https://github.com/Faugus/faugus-launcher/archive/refs/tags/%{version}.tar.gz#/%{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  meson gtk-update-icon-cache python3-devel
Requires:       python3 python3-gobject python3-requests python3-icoextract python3-pillow python3-vdf python3-psutil ImageMagick libayatana-appindicator-gtk3 libcanberra-gtk3 vulkan-loader(x86-32) bubblewrap

%description
A simple and lightweight app for running Windows games using UMU-Launcher/UMU-Proton.

%prep
%autosetup -n %{name}-%{version}

%build
%meson
%meson_build

%install
%meson_install

%files
%license LICENSE
%{_bindir}/faugus-launcher
%{_bindir}/faugus-run
%{_bindir}/faugus-run-bwrap
%{_bindir}/faugus-proton-manager
%{python3_sitelib}/faugus/
%{_datadir}/applications/*.desktop
%{_datadir}/icons/hicolor/256x256/apps/*.png
%{_datadir}/icons/hicolor/256x256/apps/faugus-mono.svg
%{_datadir}/icons/hicolor/scalable/actions/*.svg
%{_datadir}/faugus-launcher/*
%{_datadir}/locale/*/LC_MESSAGES/*.mo
%{_datadir}/metainfo/faugus-launcher.metainfo.xml

%changelog
* Tue Feb 24 2026 Faugus - 1.15.5-1
- Release 1.15.5.
