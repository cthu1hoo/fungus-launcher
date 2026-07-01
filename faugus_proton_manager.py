#!/usr/bin/env python3

import os
import re
import json
import hashlib
import threading
import time
import requests
import gi # type: ignore
import tarfile
import shutil
import platform
from pathlib import Path
import gettext

gi.require_version("Gtk", "3.0")

from gi.repository import Gtk, GLib # type: ignore
from faugus.dark_theme import apply_dark_theme
from faugus.language_config import LOCALE_DIR, lang
from faugus.path_manager import PathManager

faugus_png = PathManager.get_icon('faugus-launcher.png')
STEAM_COMPATIBILITY_PATH = Path(PathManager.user_data("Steam/compatibilitytools.d"))

# Determine the machine's native architecture for asset filtering.
MACHINE_ARCH = platform.machine().lower()  # e.g. "x86_64", "aarch64"

config_file_dir = PathManager.user_config('faugus-launcher/config.ini')
faugus_launcher_dir = PathManager.user_config('faugus-launcher')

try:
    translation = gettext.translation('faugus-proton-manager', localedir=LOCALE_DIR, languages=[lang])
    translation.install()
    _ = translation.gettext
except FileNotFoundError:
    gettext.install('faugus-proton-manager', localedir=LOCALE_DIR)
    _ = gettext.gettext

class ConfigManager:
    def __init__(self):
        self.default_config = {
            'language': lang,
        }
        self.config = {}
        self.load_config()

    def load_config(self):
        if os.path.isfile(config_file_dir):
            with open(config_file_dir) as f:
                for line in f.read().splitlines():
                    if '=' in line:
                        key, value = line.split('=', 1)
                        self.config[key.strip()] = value.strip().strip('"')

        updated = False
        for key, default_value in self.default_config.items():
            if key not in self.config:
                self.config[key] = default_value
                updated = True

        if updated or not os.path.isfile(config_file_dir):
            self.save_config()

    def save_config(self):
        if not os.path.exists(faugus_launcher_dir):
            os.makedirs(faugus_launcher_dir)

        with open(config_file_dir, 'w') as f:
            for key, value in self.config.items():
                f.write(f'{key}={value}\n')

class ProtonDownloader(Gtk.Dialog):
    def __init__(self):
        super().__init__(title=_("Faugus Proton Manager (fork)"))
        self.set_resizable(False)
        self.set_modal(True)
        self.set_icon_from_file(faugus_png)

        frame = Gtk.Frame()
        frame.set_margin_start(10)
        frame.set_margin_end(10)
        frame.set_margin_top(10)
        frame.set_margin_bottom(10)

        self.content_area = self.get_content_area()
        self.content_area.set_border_width(0)
        self.content_area.set_halign(Gtk.Align.CENTER)
        self.content_area.set_valign(Gtk.Align.CENTER)
        self.content_area.set_vexpand(True)
        self.content_area.set_hexpand(True)
        self.content_area.add(frame)

        self.progress_label = Gtk.Label(label="")
        self.progress_label.set_margin_start(10)
        self.progress_label.set_margin_end(10)
        self.progress_label.set_margin_bottom(10)
        self.content_area.add(self.progress_label)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_margin_start(10)
        self.progress_bar.set_margin_end(10)
        self.progress_bar.set_margin_bottom(10)
        self.content_area.add(self.progress_bar)

        self.notebook = Gtk.Notebook()
        self.notebook.set_halign(Gtk.Align.FILL)
        self.notebook.set_valign(Gtk.Align.FILL)
        self.notebook.set_vexpand(True)
        self.notebook.set_hexpand(True)
        frame.add(self.notebook)

        # Tab 1: GE-Proton
        self.grid_ge = Gtk.Grid()
        self.grid_ge.set_hexpand(True)
        self.grid_ge.set_row_spacing(5)
        self.grid_ge.set_column_spacing(10)
        self._loading_label_ge = Gtk.Label(label=_("Loading..."))
        self._loading_label_ge.set_halign(Gtk.Align.CENTER)
        self._loading_label_ge.set_valign(Gtk.Align.CENTER)
        self.grid_ge.attach(self._loading_label_ge, 0, 0, 2, 1)
        scroll_ge = Gtk.ScrolledWindow()
        scroll_ge.set_size_request(400, 400)
        scroll_ge.set_margin_top(10)
        scroll_ge.set_margin_bottom(10)
        scroll_ge.set_margin_start(10)
        scroll_ge.set_margin_end(10)
        scroll_ge.add(self.grid_ge)

        tab_box_ge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        tab_label_ge = Gtk.Label(label="GE-Proton")
        tab_label_ge.set_width_chars(15)
        tab_label_ge.set_xalign(0.5)
        tab_box_ge.pack_start(tab_label_ge, True, True, 0)
        tab_box_ge.set_hexpand(True)
        tab_box_ge.show_all()
        self.notebook.append_page(scroll_ge, tab_box_ge)

        # Tab 2: Proton-EM
        self.grid_em = Gtk.Grid()
        self.grid_em.set_hexpand(True)
        self.grid_em.set_row_spacing(5)
        self.grid_em.set_column_spacing(10)
        self._loading_label_em = Gtk.Label(label=_("Loading..."))
        self._loading_label_em.set_halign(Gtk.Align.CENTER)
        self._loading_label_em.set_valign(Gtk.Align.CENTER)
        self.grid_em.attach(self._loading_label_em, 0, 0, 2, 1)
        scroll_em = Gtk.ScrolledWindow()
        scroll_em.set_size_request(400, 400)
        scroll_em.set_margin_top(10)
        scroll_em.set_margin_bottom(10)
        scroll_em.set_margin_start(10)
        scroll_em.set_margin_end(10)
        scroll_em.add(self.grid_em)

        tab_box_em = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        tab_label_em = Gtk.Label(label="Proton-EM")
        tab_label_em.set_width_chars(15)
        tab_label_em.set_xalign(0.5)
        tab_box_em.pack_start(tab_label_em, True, True, 0)
        tab_box_em.set_hexpand(True)
        tab_box_em.show_all()
        self.notebook.append_page(scroll_em, tab_box_em)

        self.load_config()
        self.show_all()
        self.progress_bar.set_visible(False)
        self.progress_label.set_visible(False)

        # Fetch releases in a background thread to avoid blocking the UI.
        threading.Thread(target=self._fetch_releases_async, daemon=True).start()

        # Show the bottom progress bar during the initial fetch.
        GLib.idle_add(self._show_loading_state)

        # Add a refresh button to the action area.
        action_area = self.get_action_area()
        self._refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        self._refresh_button.set_tooltip_text(_("Refresh releases list"))
        self._refresh_button.connect("clicked", self._on_refresh_clicked)
        self._refresh_button.set_sensitive(False)
        self._refresh_button.set_margin_end(10)
        self._refresh_button.set_margin_bottom(10)
        action_area.pack_start(self._refresh_button, False, False, 0)
        self._refresh_button.show()

    def _clear_cache(self):
        """Remove cached release data for both upstreams."""
        urls = [
            "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases",
            "https://api.github.com/repos/Etaash-mathamsetty/Proton/releases",
        ]
        for url in urls:
            cache_path = self._cache_dir / self._cache_key(url)
            try:
                cache_path.unlink(missing_ok=True)
                print(f"[ProtonManager] Cache removed: {url}")
            except OSError as exc:
                print(f"[ProtonManager] Cache removal failed: {exc}")

    def _on_refresh_clicked(self, widget):
        """Clear cache and re-fetch releases."""
        if self._refresh_button.get_sensitive():
            self._clear_cache()
            self._show_loading_state()
            self._refresh_button.set_sensitive(False)
            threading.Thread(target=self._fetch_releases_async, daemon=True).start()

    def load_config(self):
        cfg = ConfigManager()
        self.language = cfg.config.get('language', '')

    @property
    def _cache_dir(self):
        """Return the cache directory for proton release data."""
        cache = Path(faugus_launcher_dir) / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        return cache

    CACHE_TTL = 300  # 5 minutes

    class RateLimitError(Exception):
        """Raised when GitHub API returns a rate-limit response."""
        pass

    class RateLimited(Exception):
        """Raised when all sources are rate-limited and no cache is available."""
        pass

    def _cache_key(self, url):
        """Generate a safe cache filename from a URL."""
        h = hashlib.sha256(url.encode()).hexdigest()[:16]
        return f"proton-releases-{h}.json"

    def _fetch_with_cache(self, url):
        """Fetch releases from a URL, using cached data if still valid.

        Falls back to cache on network errors so the UI never stays blank.
        """
        cache_path = self._cache_dir / self._cache_key(url)
        now = time.time()

        # Try to load valid cached data first.
        if cache_path.exists():
            try:
                with open(cache_path) as f:
                    entry = json.load(f)
                if now - entry["time"] < self.CACHE_TTL:
                    print(f"[ProtonManager] Cache hit: {url}")
                    return entry["data"]
                print(f"[ProtonManager] Cache expired: {url}")
            except (json.JSONDecodeError, KeyError) as exc:
                print(f"[ProtonManager] Corrupt cache, ignoring: {exc}")

        # Fetch fresh data.
        print(f"[ProtonManager] Fetching: {url}")
        try:
            releases = self._fetch_releases_from_url(url)
        except self.RateLimitError as exc:
            print(f"[ProtonManager] Rate limited: {exc}")
            # Fall back to cached data if available.
            if cache_path.exists():
                try:
                    with open(cache_path) as f:
                        entry = json.load(f)
                    print(f"[ProtonManager] Using stale cache due to rate limit")
                    return entry["data"]
                except (json.JSONDecodeError, KeyError):
                    pass
            raise self.RateLimited()

        # Save to cache.
        try:
            with open(cache_path, "w") as f:
                json.dump({"time": now, "data": releases}, f)
            print(f"[ProtonManager] Cached: {url} ({len(releases)} releases)")
        except OSError as exc:
            print(f"[ProtonManager] Cache write failed: {exc}")

        return releases

    def _show_loading_state(self):
        """Show the bottom progress bar with pulsing animation during the initial fetch."""
        self.progress_label.set_text(_("Loading..."))
        self.progress_label.set_visible(True)
        self.progress_bar.set_visible(True)
        self.progress_bar.set_fraction(0)
        GLib.timeout_add(50, self._pulse_loading_bar)
        return False

    def _hide_loading_state(self):
        """Hide the bottom progress bar and label."""
        self.progress_bar.set_visible(False)
        self.progress_label.set_visible(False)

    def _pulse_loading_bar(self):
        """Pulse the loading progress bar and reschedule."""
        if self.progress_bar.get_visible():
            self.progress_bar.pulse()
            return True
        return False

    def _fetch_releases_async(self):
        """Fetch releases from GitHub in a background thread, then update the UI."""
        print("[ProtonManager] Starting async fetch...")
        try:
            ge_releases = self._fetch_with_cache(
                "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases",
            )
            em_releases = self._fetch_with_cache(
                "https://api.github.com/repos/Etaash-mathamsetty/Proton/releases",
            )
            print(f"[ProtonManager] GE-Proton: {len(ge_releases)}, Proton-EM: {len(em_releases)}")

            # Schedule UI updates on the main thread.
            result = GLib.idle_add(self._render_releases, ge_releases, em_releases)
            print(f"[ProtonManager] GLib.idle_add returned: {result}")
        except self.RateLimited:
            print("[ProtonManager] Rate limited on all sources, no cache available")
            GLib.idle_add(self._render_rate_limited)
        except Exception as e:
            print(f"[ProtonManager] Exception in fetch thread: {e}")
            import traceback
            traceback.print_exc()
            GLib.idle_add(self._render_error, str(e))

    def _render_releases(self, ge_releases, em_releases):
        """Populate the grids with release buttons (called on the main thread)."""
        print(f"[ProtonManager] _render_releases called: GE={len(ge_releases)}, EM={len(em_releases)}")
        print(f"[ProtonManager] Grids: grid_ge children={len(self.grid_ge.get_children())}, grid_em children={len(self.grid_em.get_children())}")

        # Remove loading labels and hide the bottom progress bar.
        if self._loading_label_ge.get_parent():
            print("[ProtonManager] Removing GE loading label")
            self.grid_ge.remove(self._loading_label_ge)
        if self._loading_label_em.get_parent():
            print("[ProtonManager] Removing EM loading label")
            self.grid_em.remove(self._loading_label_em)
        self._hide_loading_state()
        self._refresh_button.set_sensitive(True)

        if not ge_releases and not em_releases:
            print("[ProtonManager] No releases to show")
            self._show_no_releases()
            return False

        for release in ge_releases:
            print(f"[ProtonManager] Adding GE release: {release['tag_name']}")
            self.add_release_to_grid(release, self.grid_ge)
        for release in em_releases:
            print(f"[ProtonManager] Adding EM release: {release['tag_name']}")
            self.add_release_to_grid(release, self.grid_em)

        print(f"[ProtonManager] After render: grid_ge children={len(self.grid_ge.get_children())}, grid_em children={len(self.grid_em.get_children())}")
        return False  # do not repeat

    def _render_error(self, error_msg):
        """Show an error label in both grids (called on the main thread)."""
        self._hide_loading_state()
        self._refresh_button.set_sensitive(True)
        for grid, label in [(self.grid_ge, self._loading_label_ge),
                            (self.grid_em, self._loading_label_em)]:
            if label.get_parent():
                grid.remove(label)
            err_label = Gtk.Label(label=_(f"Error: {error_msg}"))
            err_label.set_halign(Gtk.Align.CENTER)
            err_label.set_valign(Gtk.Align.CENTER)
            grid.attach(err_label, 0, 0, 2, 1)
            err_label.show()
        return False  # do not repeat

    def _render_rate_limited(self):
        """Show a rate-limit message in both grids (called on the main thread)."""
        self._hide_loading_state()
        self._refresh_button.set_sensitive(True)
        msg = _("GitHub API rate limit reached. Please try again later or use the refresh button.")
        for grid, label in [(self.grid_ge, self._loading_label_ge),
                            (self.grid_em, self._loading_label_em)]:
            if label.get_parent():
                grid.remove(label)
            rate_label = Gtk.Label(label=msg)
            rate_label.set_halign(Gtk.Align.CENTER)
            rate_label.set_valign(Gtk.Align.CENTER)
            rate_label.set_margin_top(20)
            grid.attach(rate_label, 0, 0, 2, 1)
            rate_label.show()
        return False  # do not repeat

    def _show_no_releases(self):
        """Show a 'no releases found' message when filtering yields nothing."""
        no_release_msg = Gtk.Label(label=_("No releases found."))
        no_release_msg.set_halign(Gtk.Align.CENTER)
        no_release_msg.set_valign(Gtk.Align.CENTER)
        self.grid_ge.attach(no_release_msg, 0, 0, 2, 1)
        self.grid_em.attach(no_release_msg, 0, 0, 2, 1)
        no_release_msg.show()

    def get_releases(self):
        """Synchronous version kept for backwards compatibility."""
        self._fetch_releases_from_url(
            "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases",
        )
        self._fetch_releases_from_url(
            "https://api.github.com/repos/Etaash-mathamsetty/Proton/releases",
        )

    def _get_arch_asset(self, assets):
        """Find the best asset for the machine's architecture.

        GE-Proton naming conventions:
        - Default (x86_64) build: ``GE-Proton11-1.tar.gz`` (no arch suffix)
        - Explicit x86_64 build: ``GE-Proton11-1-x86_64.tar.gz``
        - aarch64 build:         ``GE-Proton11-1-aarch64.tar.gz``

        On x86_64 machines we want the default or ``-x86_64`` variant.
        On aarch64 machines we want the ``-aarch64`` variant.
        """
        # First pass: look for an exact arch match (e.g. ``-aarch64.tar.gz``).
        for asset in assets:
            name = asset["name"]
            if not name.endswith((".tar.gz", ".tar.xz")):
                continue
            for ext in (".tar.xz", ".tar.gz"):
                if name.endswith(ext):
                    stem = name[: -len(ext)]
                    break
            else:
                continue
            if stem.endswith(MACHINE_ARCH):
                print(f"[ProtonManager] Selected asset for arch {MACHINE_ARCH}: {name}")
                return asset

        # Second pass (x86_64 only): the default build has no arch suffix.
        if MACHINE_ARCH == "x86_64":
            for asset in assets:
                name = asset["name"]
                if not name.endswith((".tar.gz", ".tar.xz")):
                    continue
                # Avoid picking up ``-aarch64.tar.gz`` by checking stem.
                for ext in (".tar.xz", ".tar.gz"):
                    if name.endswith(ext):
                        stem = name[: -len(ext)]
                        break
                else:
                    continue
                if not stem.endswith(MACHINE_ARCH) and not stem.endswith("aarch64"):
                    print(f"[ProtonManager] Selected default (x86_64) asset: {name}")
                    return asset

        # Fallback: return the first tar archive.
        for asset in assets:
            if asset["name"].endswith((".tar.gz", ".tar.xz")):
                print(f"[ProtonManager] No arch-specific asset found for {MACHINE_ARCH}, falling back to: {asset['name']}")
                return asset
        return None

    def _fetch_releases_from_url(self, url):
        """Fetch and filter releases from a GitHub API URL. Returns a list of release dicts."""
        page = 1
        releases = []
        seen_tags = set()

        while True:
            response = requests.get(
                url, params={"page": page, "per_page": 100}, timeout=15,
            )
            if response.status_code == 200:
                page_releases = response.json()
                if not page_releases:
                    break
                releases.extend(page_releases)
                page += 1
            elif response.status_code == 403:
                body = response.json()
                if isinstance(body, dict) and "rate limit" in body.get("message", "").lower():
                    raise self.RateLimitError("GitHub API rate limit exceeded")
                break
            else:
                break

        print(f"[ProtonManager] Fetched {len(releases)} raw releases from {url}")

        filtered = []
        for release in releases:
            tag_name = release["tag_name"]
            if tag_name in seen_tags:
                continue
            seen_tags.add(tag_name)

            if "GloriousEggroll" in url:
                if not tag_name.startswith("GE-Proton"):
                    print(f"[ProtonManager] Skipping {tag_name}: doesn't start with GE-Proton")
                    continue
                try:
                    # Two formats: "GE-Proton-9.11-1" or "GE-Proton11-1"
                    # Extract the first two numbers after "GE-Proton"
                    after = tag_name[len("GE-Proton"):]
                    nums = re.findall(r"\d+", after)
                    if len(nums) < 2:
                        print(f"[ProtonManager] Skipping {tag_name}: cannot parse version")
                        continue
                    major, minor = int(nums[0]), int(nums[1])
                    if (major, minor) < (9, 1):
                        print(f"[ProtonManager] Skipping {tag_name}: version ({major}.{minor}) < 9.1")
                        continue
                except Exception as exc:
                    print(f"[ProtonManager] Skipping {tag_name}: version parse error: {exc}")
                    continue

            elif "Etaash-mathamsetty" in url:
                if not tag_name.startswith("EM-"):
                    print(f"[ProtonManager] Skipping {tag_name}: doesn't start with EM-")
                    continue

            assets = release.get("assets", [])
            has_valid_asset = any(
                asset["name"].endswith((".tar.gz", ".tar.xz"))
                for asset in assets
            )
            if not has_valid_asset:
                print(f"[ProtonManager] Skipping {tag_name}: no tar.gz/tar.xz asset")
                continue

            filtered.append(release)

        print(f"[ProtonManager] Filtered down to {len(filtered)} releases")
        return filtered

    def add_release_to_grid(self, release, grid):
        tag_name = release["tag_name"]
        display_tag_name = f"proton-{tag_name}" if tag_name.startswith("EM-") else tag_name

        print(f"[ProtonManager] add_release_to_grid: tag={tag_name}, display={display_tag_name}, grid_children={len(grid.get_children())}")

        row_index = len(grid.get_children()) // 2
        print(f"[ProtonManager]   row_index={row_index}")

        label = Gtk.Label(label=display_tag_name, xalign=0)
        label.set_halign(Gtk.Align.START)
        label.set_hexpand(True)
        grid.attach(label, 0, row_index, 1, 1)
        label.show()

        version_path = self.get_installed_path(display_tag_name)
        is_installed = os.path.exists(version_path)

        button = Gtk.Button(label=_("Remove") if is_installed else _("Download"))
        button.connect("clicked", self.on_button_clicked, release)
        button.set_size_request(120, -1)
        grid.attach(button, 1, row_index, 1, 1)
        button.show()

    def get_installed_path(self, tag_name):
        tag_lower = tag_name.lower()

        if STEAM_COMPATIBILITY_PATH.exists():
            for folder in STEAM_COMPATIBILITY_PATH.iterdir():
                folder_name_lower = folder.name.lower()
                if folder_name_lower.endswith(tag_lower):
                    return folder
                if tag_lower.startswith("proton-"):
                    if folder_name_lower.endswith(tag_lower[len("proton-"):]):
                        return folder

        return STEAM_COMPATIBILITY_PATH / tag_name

    def update_button(self, button, new_label):
        button.set_label(new_label)
        button.set_sensitive(True)

    def on_button_clicked(self, widget, release):
        tag_name = release["tag_name"]
        if tag_name.startswith("EM-"):
            tag_name = f"proton-{tag_name}"

        version_path = self.get_installed_path(tag_name)

        if os.path.exists(version_path):
            self.on_remove_clicked(widget, release)
        else:
            self.progress_bar.set_visible(True)
            self.progress_label.set_visible(True)
            self.on_download_clicked(widget, release)

    def disable_all_buttons(self):
        for grid in (self.grid_ge, self.grid_em):
            for child in grid.get_children():
                if isinstance(child, Gtk.Button):
                    child.set_sensitive(False)

    def enable_all_buttons(self):
        for grid in (self.grid_ge, self.grid_em):
            for child in grid.get_children():
                if isinstance(child, Gtk.Button):
                    child.set_sensitive(True)

    def on_download_clicked(self, widget, release):
        self.disable_all_buttons()
        asset = self._get_arch_asset(release["assets"])
        if asset:
            self.download_and_extract(
                asset["browser_download_url"],
                asset["name"],
                release["tag_name"],
                widget
            )
        else:
            print(f"[ProtonManager] No suitable asset found for {release['tag_name']}")
            self.update_button(widget, _("Download"))
            self.enable_all_buttons()

    def download_and_extract(self, url, filename, tag_name, button):
        button.set_label(_("Downloading..."))
        display_tag_name = f"proton-{tag_name}" if tag_name.startswith("EM-") else tag_name
        self.progress_label.set_text(_("Downloading %s...") % display_tag_name)
        self.progress_label.set_visible(True)
        self.progress_bar.set_visible(True)
        self.progress_bar.set_fraction(0)
        button.set_sensitive(False)

        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

        if not os.path.exists(STEAM_COMPATIBILITY_PATH):
            os.makedirs(STEAM_COMPATIBILITY_PATH)

        response = requests.get(url, stream=True)
        total_size = int(response.headers.get("content-length", 0))
        downloaded_size = 0

        tar_file_path = os.path.join(os.getcwd(), filename)
        with open(tar_file_path, "wb") as file:
            for data in response.iter_content(1024):
                file.write(data)
                downloaded_size += len(data)
                progress = downloaded_size / total_size if total_size > 0 else 0
                self.progress_bar.set_fraction(progress)
                self.progress_bar.set_text(f"{int(progress * 100)}%")

                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
            file.flush()
            os.fsync(file.fileno())

        self.extract_tar_and_update_button(tar_file_path, tag_name, button)

    def extract_tar_and_update_button(self, tar_file_path, tag_name, button):
        button.set_label(_("Extracting..."))
        display_tag_name = f"proton-{tag_name}" if tag_name.startswith("EM-") else tag_name
        self.progress_label.set_text(_("Extracting %s...") % display_tag_name)
        self.progress_bar.set_fraction(0)
        self.progress_bar.set_text("0%")

        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

        mode = 'r:xz' if tar_file_path.endswith('.tar.xz') else 'r:gz'

        try:
            with tarfile.open(tar_file_path, mode) as tar:
                total_members = len(tar.getmembers())
                extracted_members = 0

                temp_dir = os.path.join(STEAM_COMPATIBILITY_PATH, f"temp_{tag_name}")
                os.makedirs(temp_dir, exist_ok=True)

                for member in tar.getmembers():
                    tar.extract(member, path=temp_dir, filter="fully_trusted")
                    extracted_members += 1
                    progress = extracted_members / total_members
                    self.progress_bar.set_fraction(progress)
                    self.progress_bar.set_text(f"{int(progress * 100)}%")

                    while Gtk.events_pending():
                        Gtk.main_iteration_do(False)

                extracted_dir = None
                for item in os.listdir(temp_dir):
                    item_path = os.path.join(temp_dir, item)
                    if os.path.isdir(item_path):
                        extracted_dir = item_path
                        break

                if extracted_dir:
                    final_dir = os.path.join(STEAM_COMPATIBILITY_PATH, os.path.basename(extracted_dir))
                    if os.path.exists(final_dir):
                        shutil.rmtree(final_dir)
                    shutil.move(extracted_dir, STEAM_COMPATIBILITY_PATH)

                shutil.rmtree(temp_dir)

            os.remove(tar_file_path)

            self.update_button(button, _("Remove"))
            self.progress_bar.set_visible(False)
            self.progress_label.set_visible(False)

        except Exception as e:
            print(f"Error during extraction: {e}")
            self.progress_label.set_text(_("Error during extraction"))
            self.update_button(button, _("Download"))
        finally:
            self.enable_all_buttons()
            button.set_sensitive(True)

    def on_remove_clicked(self, widget, release):
        version_path = self.get_installed_path(release["tag_name"])
        if version_path and os.path.exists(version_path):
            try:
                shutil.rmtree(version_path)
                self.update_button(widget, _("Download"))
            except Exception:
                pass

def main():
    apply_dark_theme()
    win = ProtonDownloader()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()

if __name__ == "__main__":
    main()
