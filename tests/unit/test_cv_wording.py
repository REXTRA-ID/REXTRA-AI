"""Rewrites from a real model answer (29-12-2026): what may reach the CV."""
import pytest

from app.api.v1.features.cv.wording import is_advice, new_words

SALES = ("Membersihkan data penjualan 12.000 baris dengan Python dan SQL. Membuat dashboard Looker Studio untuk tim "
         "penjualan. Dashboard dipakai 3 tim setiap minggu; waktu laporan turun dari 2 hari menjadi 3 jam.")
CONTEST = ("Ketua Tim Lomba Analisis Data Nasional Menganalisis data transportasi publik dan menyusun rekomendasi "
           "kebijakan. Juara 2 dari 85 tim.")
MARKET = "Mengumpulkan dan mengolah data survei pasar. Laporan dipakai klien untuk menentukan harga."
HIKE = "Mengikuti pendakian dan kegiatan konservasi. Mengikuti kegiatan pendakian gunung dan upaya konservasi alam."
SQL = "Peserta Kursus SQL Lanjutan Belajar window function dan optimasi query."


@pytest.mark.parametrize("text,source", [
    ("Membersihkan 12.000 baris data penjualan menggunakan Python dan SQL", SALES),
    ("Menurunkan waktu pelaporan dari 2 hari menjadi 3 jam melalui dashboard Looker Studio", SALES),
    ("Menganalisis data transportasi publik dan menyusun rekomendasi kebijakan sebagai Ketua Tim hingga meraih "
     "Juara 2 dari 85 tim nasional", CONTEST),
    ("Menyusun laporan survei pasar yang digunakan klien untuk penentuan harga", MARKET),
    ("Cleaned sales data using Python and SQL", "Clean sales data with Python and SQL"),
])
def test_the_users_own_words_may_be_rearranged(text, source):
    assert new_words(text, source) == [] and not is_advice(text)


@pytest.mark.parametrize("text,source,word", [
    ("Mengelola logistik dan koordinasi tim dalam kegiatan pendakian gunung", HIKE, "logistik"),
    ("Meningkatkan efisiensi pengambilan data dengan window function dan optimasi query dalam SQL", SQL, "efisiensi"),
    ("Menyusun laporan yang digunakan klien sebagai dasar utama strategi penetapan harga", MARKET, "strategi"),
    ("Membersihkan data penjualan untuk memastikan akurasi laporan", SALES, "akurasi"),
    ("Memimpin pendakian gunung dan kegiatan konservasi alam", HIKE, "memimpin"),
])
def test_new_claims_are_found(text, source, word):
    assert word in new_words(text, source)


def test_a_similar_word_is_not_a_relative():
    assert new_words("Membuat situs dan basis data", "Membuat situs") == ["basis", "data"]


def test_advice_is_not_cv_text():
    assert is_advice("Membangun model regresi, namun sebutkan alat atau library Python yang kamu gunakan.")
    assert is_advice("Dihadiri [jumlah] peserta")
    assert not is_advice("Menyusun survei kepuasan mahasiswa")


# Portofolio text is often chatty; a faithful rewrite uses the formal word.
SPONSOR = "Koordinator Sponsor aku ngurusin sponsor gitu, nelpon sama kirim proposal ke 12 toko"


@pytest.mark.parametrize("text,source", [
    ("Menghubungi dan mengirimkan proposal sponsorship kepada 12 toko", SPONSOR),
    ("Mengurus sponsor dengan menelepon dan mengirim proposal kepada 12 toko", SPONSOR),
    ("Mengumpulkan dana bersama teman", "ngumpulin duit bareng temen"),
])
def test_formal_words_for_chatty_ones_are_not_new(text, source):
    assert new_words(text, source) == []


@pytest.mark.parametrize("text,word", [
    ("Mengirim proposal dan bernegosiasi dengan 12 toko", "bernegosiasi"),
    ("Mengirim proposal kepada 12 toko mitra", "mitra"),
    ("Mengirim proposal kepada 12 toko dan mengumpulkan dana", "dana"),
])
def test_chatty_text_does_not_open_the_door_to_claims(text, word):
    assert word in new_words(text, SPONSOR)
