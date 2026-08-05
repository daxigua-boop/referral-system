"""Unit tests for the pure helpers - no database involved."""

from app.utils.code import CODE_ALPHABET, generate_referral_code, normalize_referral_code
from app.utils.email import normalize_email


class TestReferralCode:
    def test_uses_configured_length(self) -> None:
        assert len(generate_referral_code(8)) == 8
        assert len(generate_referral_code(12)) == 12

    def test_excludes_ambiguous_characters(self) -> None:
        code = generate_referral_code(200)
        assert set(code) <= set(CODE_ALPHABET)
        # 0/O and 1/I/L are the classic transcription traps.
        assert not (set(code) & set("01OIL"))

    def test_codes_are_not_sequential(self) -> None:
        codes = {generate_referral_code(8) for _ in range(500)}
        assert len(codes) == 500, "codes should be random, not colliding or predictable"

    def test_normalization_is_forgiving(self) -> None:
        assert normalize_referral_code(" abc234 ") == "ABC234"
        assert normalize_referral_code("abc-234") == "ABC234"


class TestEmailNormalization:
    def test_lowercases_and_trims(self) -> None:
        assert normalize_email("  Alice@Example.COM ") == "alice@example.com"

    def test_strips_plus_alias_for_known_providers(self) -> None:
        assert normalize_email("alice+ref1@gmail.com") == "alice@gmail.com"
        assert normalize_email("alice+x@outlook.com") == "alice@outlook.com"

    def test_removes_dots_for_google_domains(self) -> None:
        assert normalize_email("al.ice@gmail.com") == "alice@gmail.com"
        assert normalize_email("al.ice@googlemail.com") == "alice@gmail.com"

    def test_keeps_local_part_for_unknown_domains(self) -> None:
        # Dot-insensitivity is provider-specific, so we must not assume it.
        assert normalize_email("al.ice@example.com") == "al.ice@example.com"

    def test_all_gmail_variants_collapse_to_one_identity(self) -> None:
        variants = [
            "alice@gmail.com",
            "Alice@Gmail.com",
            "al.ice@gmail.com",
            "alice+referral@gmail.com",
            "AL.ICE+abuse@googlemail.com",
        ]
        assert len({normalize_email(v) for v in variants}) == 1
