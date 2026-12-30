"""Word checker for rewrites (spec 8.2: no invented facts).

A rewrite may reorder and tighten the user's text, but a content word that has
no relative in that text is a new claim ("logistik", "efisiensi"). The check is
deliberately strict: a refused rewrite only means the user edits by hand.
"""
import re

_PREFIXES = ("menge", "meng", "meny", "mem", "men", "me", "penge", "peng", "peny", "pem", "pen", "per", "pe",
             "ber", "ter", "di", "ke", "se")
_SUFFIXES = ("kannya", "annya", "kan", "nya", "an", "i", "ing", "ship", "ed", "es", "s", "d")
_MIN_STEM = 4

# Connecting words and plain verbs of doing: they add no fact.
_NEUTRAL = set("""
digunakan dipakai yang dan atau di ke kepada dari dengan bersama untuk pada dalam oleh sebagai serta hingga sampai secara lalu kemudian agar bagi
para sebuah setiap antara tentang terhadap berdasarkan melalui menggunakan memakai termasuk selama saat ketika
adalah merupakan menjadi telah sudah juga ini itu tersebut dapat lebih total sebanyak sekitar berupa
membuat menyusun membangun menulis mengerjakan melakukan menghasilkan menyajikan menyelesaikan meraih
the a an and or of to in on at by for from with as into using used that which who was were is are be been this these
their its via through per over across built build created create made make wrote produced completed achieved
""".split())

# Words a summary needs that say nothing new about the user.
SUMMARY_WORDS = """mahasiswa mahasiswi jurusan program studi posisi target karier karir pengalaman memiliki berpengalaman
tertarik minat berminat mencari menuju menargetkan bertujuan ingin bidang kemampuan keterampilan sedang menempuh
student studying position role career experience experienced interested seeking aiming field skills""".split()

# Opening verbs that claim a result or a rank; they must come from the user.
_CLAIMS = set("""
meningkatkan menurunkan mempercepat mengoptimalkan mengefisienkan menghemat memaksimalkan memimpin mengepalai mengelola
increased improved reduced decreased accelerated optimized saved maximized led headed managed boosted
""".split())

# Chatty words and their formal forms: the formal one adds no fact.
_SAME = [
    {"nelpon", "nelfon", "telpon", "telfon", "telepon", "menelepon", "menelpon", "menghubungi"},
    {"temen", "temenan", "teman", "rekan"},
    {"duit", "uang", "dana"},
]

# For every prompt that asks for a rewrite: what new_words() refuses.
OWN_WORDS_RULE = """- A suggestion is thrown away when it has a noun, verb or adjective that the user's text does not have. Reuse the user's own words, only in their formal form; do not swap them for synonyms. Stop where the user's facts stop: no ending that says what it was for ("untuk mendukung ...", "guna meningkatkan ...", "to ensure ..."), no "secara efektif", no wider group than the user named.
"""

# A rewrite is printed in the CV, so it must not talk to the user.
_ADVICE = re.compile(
    r"\b(kamu|anda|sebutkan|tambahkan|tuliskan|cantumkan|jelaskan|misalnya|you|your|please|mention|specify)\b|\[|\]|\bXX?\b",
    re.IGNORECASE,
)


def is_advice(text: str) -> bool:
    return bool(_ADVICE.search(text))


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def _stems(word: str) -> set[str]:
    out = {word}
    for p in _PREFIXES:
        if word.startswith(p):
            out.add(word[len(p):])
    for w in list(out):
        for s in _SUFFIXES:
            if w.endswith(s):
                out.add(w[: -len(s)])
    return {w for w in out if len(w) >= _MIN_STEM}


def new_words(output: str, source: str) -> list[str]:
    """Content words of `output` without a relative in `source`.

    The first word is free, so a rewrite may choose a better opening verb,
    unless that verb is itself a claim.
    """
    known = set(_words(source))
    for same in _SAME:
        if known & same:
            known |= same
    missing: list[str] = []
    for i, w in enumerate(_words(output)):
        if (i == 0 and w not in _CLAIMS) or w in _NEUTRAL or w in known or w in missing:
            continue
        if any(stem in k for stem in _stems(w) for k in known if len(k) >= _MIN_STEM):
            continue
        missing.append(w)
    return missing
