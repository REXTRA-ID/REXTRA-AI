"""The CV number checker: every number the AI writes must come from the user's own text."""
from app.api.v1.features.cv.numbers import numbers_in, unsupported_numbers


def test_thousand_separators_match_plain_digits():
    assert unsupported_numbers("Melayani 1.000 pelanggan", "melayani 1000 pelanggan") == []
    assert unsupported_numbers("Served 1,000 customers", "melayani 1.000 pelanggan") == []


def test_decimal_comma_matches_decimal_point():
    assert unsupported_numbers("IPK 3.61", "IPK 3,61") == []


def test_invented_number_is_reported():
    assert unsupported_numbers("Diakses oleh 500+ pengguna", "Membuat aplikasi kasir") == ["500"]


def test_count_does_not_justify_percent():
    assert unsupported_numbers("Menaikkan penjualan 20%", "Melibatkan 20 orang") == ["20%"]
    assert unsupported_numbers("Menaikkan penjualan 20%", "penjualan naik 20 persen") == []


def test_number_words_in_source_count():
    assert unsupported_numbers("Memimpin 5 anggota", "memimpin lima anggota") == []
    assert unsupported_numbers("Melatih 50 peserta", "melatih lima puluh peserta") == []
    assert unsupported_numbers("Placed 3rd of 40 teams", "juara ketiga dari 40 tim") == []


def test_number_words_in_output_are_checked():
    assert unsupported_numbers("Memimpin lima anggota", "memimpin tim") == ["5"]


def test_idioms_are_not_numbers():
    assert unsupported_numbers("Salah satu dari tim inti", "tim inti") == []
    assert unsupported_numbers("One of the core team", "tim inti") == []


def test_multiplier_words():
    assert unsupported_numbers("Dana Rp1,5 juta", "dana sebesar Rp1.500.000") == []
    assert unsupported_numbers("Dana Rp15 juta", "dana sebesar Rp1.500.000") == ["15000000"]


def test_numbers_in_returns_values_with_percent_flag():
    assert numbers_in("naik 12,5% dari 2.400 menjadi 2.700") == {
        ("12.5", True), ("2400", False), ("2700", False)}
