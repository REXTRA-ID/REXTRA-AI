"""Word checker for rewrites (spec 8.2: no invented facts).

A rewrite may reorder and tighten the user's text, but a content word that has
no relative in that text is a new claim ("logistik", "efisiensi"). The check is
deliberately strict: a refused rewrite only means the user edits by hand.

An English rewrite of Indonesian text shares almost no words with it, so there
only claims and praise are checked (english_claims) and the app asks the user
to check the translation.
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

ENGLISH_WORDS_RULE = """- The user's text is mostly Indonesian. Translate it faithfully: every fact in a suggestion must be in that text. A suggestion is thrown away when it claims something the text does not say ("improved", "increased", "led", "managed") or praises ("strong", "expertise", "impactful", "successfully"). Stop where the user's facts stop: no "to ensure ...", no "to support ...".
- When the text only says that something rose or changed, state it as its own fact ("Wrote 30 scripts; followers rose from 2,000 to 3,500"). Never say the user's work caused it: no "contributing to", "resulting in", "leading to", "increasing ...".
"""

# Claims in an English rewrite, each with the words that support it. Bare roots
# are avoided on purpose: "jurusan" has "urus", "literatur" has "atur", and
# "tingkat nasional" is not an increase.
_INCREASE = r"meningkat\w*|ditingkat\w*|peningkatan|tingkatkan|naik|menaik\w*|kenaikan|bertambah|increas\w*|rose"
# The user's own words for having caused a result; "naik" alone is not one.
_CAUSE = (r"sehingga|berkat|menyebabkan|mengakibatkan|berdampak|berkontribusi|kontribusi|membantu|mendorong|"
          r"meningkatkan|ditingkatkan|menaikkan|menambah|increas(?:ed|ing)|grew|boost\w*|contribut\w*|help(?:ed|ing)|"
          r"result(?:ed|ing) in|le(?:d|ading) to")
_EN_CLAIMS = [(re.compile(rf"\b(?:{claim})\b", re.IGNORECASE), re.compile(rf"\b(?:{proof})\b", re.IGNORECASE))
              for claim, proof in [
    (r"led(?! to\b)|leading(?! to\b)|headed|heading|spearhead\w*|directed|oversaw|overseeing|supervised|supervising",
     r"(?:me)?mimpin\w*|dipimpin|pemimpin|pimpinan|ketua\w*|mengetuai|kepala|mengepalai|kapten|mengawasi|"
     r"led|lead|leader|head|headed|chief|captain|supervis\w*|direct(?:ed|or)"),
    (r"contribut(?:ed|ing|es?) (?:\w+ly )?(?:to|towards?)|result(?:ed|ing) in|le(?:d|ading) to|caus(?:ed|ing)|"
     r"help(?:ed|ing) (?:to )?(?:grow|increase|raise|boost|drive)|"
     r"(?:drove|driving) (?:\w+ ){0,3}(?:growth|increases?|engagement|sales|traffic|followers)", _CAUSE + r"|menghasilkan"),
    # "Followers increased" states a result; "Wrote posts, increasing followers"
    # says the posts caused it.
    (r"(?:(?<=, )|(?<=\band )|(?<=\bby ))(?:increas(?:ed|ing)|grew|growing) "
     r"(?!from\b|to\b|by\b)", _CAUSE),
    (r"managed|managing", r"(?:me)?ngelola\w*|dikelola|pengelola\w*|(?:me)?ngatur\w*|diatur|pengaturan|(?:me)?ngurus\w*|"
     r"diurus|mengoordinas\w*|mengkoordinas\w*|manajer|memimpin|ketua|kepala|manag\w*|head|led|leader"),
    (r"increas\w*|boost\w*|grew|maximi[sz]\w*", _INCREASE + r"|memaksimalkan|boost\w*|grew|maximi[sz]\w*"),
    (r"improv\w*|enhanc\w*|strengthened|strengthening",
     _INCREASE + r"|(?:mem|di)?perbaik\w*|membaik|memperkuat|improv\w*|enhanc\w*|strengthened"),
    (r"reduc\w*|decreas\w*|cut|cutting|lowered|lowering|minimi[sz]\w*",
     r"turun|menurun\w*|diturunkan|penurunan|berkurang|(?:me)?ngurangi|dikurangi|pengurangan|memangkas|(?:meng)?hemat|"
     r"reduc\w*|decreas\w*|cut|lowered|minimi[sz]\w*"),
    (r"accelerat\w*|sped", r"(?:mem|di)?percepat\w*|lebih cepat|accelerat\w*|sped|faster"),
    (r"optimi[sz]\w*|streamlin\w*",
     r"optimasi|optimalisasi|(?:meng|di)optimal\w*|mengefisien\w*|menyederhanakan|optimi[sz]\w*|streamlin\w*"),
    (r"saved|saving", r"(?:meng)?hemat|penghematan|menghemat|saved|saving"),
    (r"successful\w*", r"berhasil|sukses|successful\w*"),
    (r"effective\w*", r"efektif|effective\w*"),
    (r"efficien\w*", r"efisien\w*|efficien\w*"),
    (r"strategic\w*", r"strateg\w*"),
]]
# Praise counts only when the user wrote the same word.
_EN_PRAISE = re.compile(
    r"\b(strong|proven|expert\w*|impactful|skilled|proficien\w*|excellent|outstanding|exceptional\w*|seamless\w*|"
    r"dynamic|passionate|highly|extensive|innovative|dedicated|motivated|comprehensive|robust|significant\w*|"
    r"talented|hardworking|driven)\b", re.IGNORECASE)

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


def english_claims(output: str, source: str) -> list[str]:
    """Claims and praise in an English `output` that `source` does not support."""
    known = set(_words(source))
    found = [m[0].lower() for claim, proof in _EN_CLAIMS if not proof.search(source) for m in claim.finditer(output)]
    return found + [w for w in (m[0].lower() for m in _EN_PRAISE.finditer(output)) if w not in known]
