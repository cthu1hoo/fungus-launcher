#!/bin/sh -e

export VERSION=1.15.13
export DIST=.fc43 # note dot before 43

sudo dnf install rpm-build rpmdevtools redhat-rpm-config git
sudo dnf builddep faugus-launcher.spec

mkdir -p ~/rpmbuild/SOURCES

# need to commit changes first
git archive --format=tar.gz --prefix=faugus-launcher-${VERSION}/ -o ~/rpmbuild/SOURCES/faugus-launcher-${VERSION}.tar.gz HEAD

rpmbuild -bb faugus-launcher.spec --define "dist $DIST" --define "pkg_version $VERSION" --define "ci_pipeline_iid 1" --define "ci_commit_short_sha $(git rev-parse --short HEAD)"

SHORT_SHA=$(git rev-parse --short HEAD)
sudo rpm -Uvh --oldpackage --force ~/rpmbuild/RPMS/noarch/faugus-launcher-${VERSION}-1.${SHORT_SHA}.fc43.noarch.rpm
