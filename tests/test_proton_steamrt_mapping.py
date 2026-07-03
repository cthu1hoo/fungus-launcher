"""Tests for proton-to-SteamRuntime version mapping helpers."""

from fungus.umu_manager import extract_proton_version, proton_to_steamrt_variant


class TestExtractProtonVersion:
    """Tests for the extract_proton_version helper."""

    def test_proton_official_11(self):
        assert extract_proton_version("Proton-11.0-1") == "11"

    def test_proton_official_10(self):
        assert extract_proton_version("Proton-10.0-1") == "10"

    def test_proton_official_9(self):
        assert extract_proton_version("Proton-9.0-1") == "9"

    def test_ge_proton_11(self):
        assert extract_proton_version("GE-Proton11-1") == "11"

    def test_ge_proton_10(self):
        assert extract_proton_version("GE-Proton10-1") == "10"

    def test_ge_proton_9(self):
        assert extract_proton_version("GE-Proton9-11") == "9"

    def test_em_proton(self):
        assert extract_proton_version("EM-1.0") == "1"

    def test_empty_string(self):
        assert extract_proton_version("") is None

    def test_none(self):
        assert extract_proton_version(None) is None

    def test_unknown_prefix(self):
        # Unknown prefixes are not stripped, so parsing fails
        assert extract_proton_version("Unknown-5.0") is None

    def test_no_version_number(self):
        assert extract_proton_version("Proton-") is None

    def test_ge_proton_no_number(self):
        assert extract_proton_version("GE-Proton") is None


class TestProtonToSteamrtVariant:
    """Tests for the proton_to_steamrt_variant helper."""

    def test_proton_11(self):
        assert proton_to_steamrt_variant("Proton-11.0-1") == "steamrt4"

    def test_proton_10(self):
        assert proton_to_steamrt_variant("Proton-10.0-1") == "steamrt3"

    def test_proton_9(self):
        assert proton_to_steamrt_variant("Proton-9.0-1") == "steamrt3"

    def test_ge_proton_11(self):
        assert proton_to_steamrt_variant("GE-Proton11-1") == "steamrt4"

    def test_ge_proton_10(self):
        assert proton_to_steamrt_variant("GE-Proton10-1") == "steamrt3"

    def test_ge_proton_9(self):
        assert proton_to_steamrt_variant("GE-Proton9-11") == "steamrt3"

    def test_em_proton(self):
        assert proton_to_steamrt_variant("EM-1.0") == "steamrt3"

    def test_empty_fallback(self):
        assert proton_to_steamrt_variant("") == "steamrt3"

    def test_none_fallback(self):
        assert proton_to_steamrt_variant(None) == "steamrt3"

    def test_unknown_prefix_fallback(self):
        # Unknown prefix → no version extracted → falls back to steamrt3
        assert proton_to_steamrt_variant("Unknown-5.0") == "steamrt3"

    def test_no_version_fallback(self):
        assert proton_to_steamrt_variant("Proton-") == "steamrt3"
