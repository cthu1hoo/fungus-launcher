Name:           fungus-launcher
version:        %{pkg_version}
release:        %{ci_pipeline_iid}.%{ci_commit_short_sha}%{?dist}
Summary:        A simple and lightweight app for running Windows games using UMU-Launcher

License:        MIT
URL:            https://github.com/cthu1hoo/fungus-launcher
# commit-pinned archive of the exact tree this package was built from.
# the basename must stay %{name}-%{version}.tar.gz: the local CI creates
# the tarball with git archive under that name and rpmbuild matches by
# basename (the URL is never actually fetched).
Source0:        https://github.com/cthu1hoo/fungus-launcher/archive/%{ci_commit_short_sha}/%{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  meson gtk-update-icon-cache python3-devel
Requires:       python3 python3-gobject python3-requests python3-icoextract python3-pillow python3-psutil libcanberra-gtk3 vulkan-loader(x86-32) bubblewrap

%description
A simple and lightweight app for running Windows games using UMU-Launcher/UMU-Proton.

%prep
%autosetup -n %{name}-%{version}

%build
%meson -Dpkg_version=%{pkg_version} -Drelease=%{ci_pipeline_iid}.%{ci_commit_short_sha}%{?dist}
%meson_build

%install
%meson_install

%files
%license LICENSE
%{_bindir}/fungus-launcher
%{_bindir}/fungus-run
%{_bindir}/fungus-proton-manager
%{python3_sitelib}/fungus/
%{_datadir}/applications/*.desktop
%{_datadir}/icons/hicolor/256x256/apps/*.png

%changelog
