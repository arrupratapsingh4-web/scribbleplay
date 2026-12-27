"""Offline English dictionary loader, proper-noun filter, and WordNet lookup for ScribblePlay."""

from __future__ import annotations

from functools import lru_cache
import re
from pathlib import Path
import threading

from config import DICTIONARY_PATH, NLTK_DATA_DIR

_ALPHA_RE = re.compile(r"^[A-Z]+$")

# Common English vocabulary words that also happen to appear as names.
_PRESERVE_COMMON_VOCAB: frozenset[str] = frozenset({
    "MARK", "BILL", "ROSE", "HOPE", "GRACE", "WILL", "MAY",
    "APRIL", "JUNE", "AUGUST", "DAISY", "LILY", "IRIS", "VIOLET", "IVY",
    "HAZEL", "OLIVE", "SAGE", "AMBER", "JADE", "RUBY", "PEARL", "CRYSTAL",
    "JOY", "FAITH", "CHARITY", "VICTOR", "FRANK", "EARL", "KING", "DEAN",
    "DUKE", "GLEN", "DALE", "LANE", "REED", "BROOK", "CLIFF", "CLAY",
    "COLE", "PAGE", "GRANT", "CHASE", "MILES", "WARREN", "WADE", "ROSS",
    "WARD", "FOSTER", "HUNTER", "MASON", "COOPER", "CARTER", "PARKER",
    "BAKER", "TANNER", "ARCHER", "PORTER", "SPENCER", "FLETCHER", "TAYLOR",
    "WALKER", "PALMER", "WINTER", "AUTUMN", "DAWN", "STAR", "SKY", "PENNY",
    "MISS", "ELSE", "ART", "BARB", "BARN", "BARON", "BASIL", "BAY",
    "BEAR", "BEAU", "BEE", "BELL", "BERRY", "BIRD", "BUD", "BUCK",
    "CAROL", "CHERRY", "CORAL", "DART", "DREW", "EAST", "EVE", "FERN",
    "FLORA", "FOREST", "GALE", "GINGER", "GLORY", "HARMONY", "HEATH",
    "HEATHER", "HOLLY", "HONEY", "JACK", "JASMINE", "JEAN", "JEWEL", "KIT",
    "LANCE", "LAUREL", "LEE", "MAJOR", "MERRY", "NICK", "NORM", "OPAL",
    "PANSY", "PAT", "PEACE", "PEPPER", "POPPY", "PRUDENCE", "RAY", "ROB",
    "ROBIN", "ROCKY", "ROSY", "RUSTY", "SANDY", "SCARLET", "SHELL",
    "SPRING", "STERLING", "STORM", "SUMMER", "SUNNY", "TRINITY", "VALE",
    "VERITY", "WEST", "WREN", "DON", "VAN", "GUY", "HUE",
    # Closed-class common words that lack full WordNet entries
    "THE", "AND", "FOR", "ARE", "YOU", "SHE", "HER", "HIS", "OUR", "ITS",
    "WHO", "WHY", "HOW", "ALL", "ANY", "CAN", "HAD", "HAS", "WAS", "DID",
    "OWN", "SUE",
})

# Personal names, place names, and brand names to reject even when obscure slang nouns exist.
_CURATED_EXCLUDED_NAMES: frozenset[str] = frozenset({
    "TOM", "JOHN", "BOB", "DAN", "TIM", "BEN", "SAM", "JIM", "JOE", "DAVE",
    "MIKE", "ALEX", "ADAM", "PAUL", "PETER", "RON", "ROY", "TED", "KEN",
    "CHAD", "BRAD", "KYLE", "RYAN", "LIAM", "NOAH", "LUKE", "OWEN", "ERIC",
    "CARL", "GARY", "GREG", "JEFF", "KEITH", "KEVIN", "LARRY", "SCOTT",
    "SEAN", "STEVE", "TONY", "WALT", "SARAH", "ALICE", "MARY", "DAVID",
    "MAYA", "ARRU", "MANSI", "EMMA", "OLIVIA", "SOPHIA", "AVA", "MIA",
    "ANNA", "BETH", "CLARA", "ELLA", "EMILY", "HANNAH", "JANE", "JENNY",
    "JULIA", "KATE", "KATIE", "LAURA", "LISA", "LUCY", "MARIA", "MOLLY",
    "NINA", "NORA", "RACHEL", "RUTH", "SARA", "SUSAN",
    "INDIA", "PARIS", "LONDON", "ROME", "BERLIN", "TOKYO", "DELHI",
    "TEXAS", "ALASKA", "BOSTON", "ALAMO", "BANGKOK", "BRISTOL", "FLORENCE",
    "CAESAR", "APOLLO", "JORDAN", "LOUIS", "LEWIS", "KELLY", "KENT",
    "GOOGLE", "YAHOO", "HONDA", "TOYOTA", "NIKE", "ADIDAS", "XEROX",
    "KODAK", "PEPSI",
})

_POS_MAP = {
    "n": "noun",
    "v": "verb",
    "a": "adjective",
    "s": "adjective",
    "r": "adverb",
}


class _OfflineWordNet:
    """Thread-safe offline NLTK WordNet & Names corpus wrapper."""

    def __init__(self, nltk_dir: Path = NLTK_DATA_DIR) -> None:
        self._lock = threading.RLock()
        self._loaded = False
        self._available = False
        self._wn = None
        self._names: frozenset[str] = frozenset()
        self._nltk_dir = Path(nltk_dir)

    def ensure_loaded(self) -> bool:
        if self._loaded:
            return self._available
        with self._lock:
            if self._loaded:
                return self._available
            try:
                import nltk  # type: ignore
                if str(self._nltk_dir) not in nltk.data.path:
                    nltk.data.path.insert(0, str(self._nltk_dir))
                from nltk.corpus import names as nltk_names, wordnet as wn  # type: ignore

                wn.ensure_loaded()
                loaded_names = {
                    w.strip().upper()
                    for w in (nltk_names.words("male.txt") + nltk_names.words("female.txt"))
                    if w.strip().isalpha()
                }
                self._wn = wn
                self._names = frozenset(loaded_names)
                self._available = True
            except Exception:
                self._wn = None
                self._names = frozenset()
                self._available = False
            finally:
                self._loaded = True
            return self._available


_WORDNET_SINGLETON = _OfflineWordNet()


def warm_wordnet() -> bool:
    """Warm the offline WordNet & Names corpora safely (safe for background startup)."""
    return _WORDNET_SINGLETON.ensure_loaded()


class WordDictionary:
    """Fast O(1) in-memory uppercase English dictionary with offline WordNet filtering & definitions."""

    def __init__(
        self,
        words: set[str] | None = None,
        source_name: str = "unknown",
        enable_wordnet: bool = True,
        eager_wordnet: bool = True,
    ) -> None:
        self._words: set[str] = words if words is not None else set()
        self.source_name = source_name
        self._enable_wordnet = bool(enable_wordnet)
        if self._enable_wordnet and eager_wordnet:
            self._enable_wordnet = _WORDNET_SINGLETON.ensure_loaded()

    @classmethod
    def load_from_file(cls, path: Path = DICTIONARY_PATH, eager_wordnet: bool = True) -> "WordDictionary":
        words: set[str] = set()
        if path.exists():
            with path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    w = line.strip().upper()
                    if len(w) >= 2 and _ALPHA_RE.match(w):
                        words.add(w)
        return cls(words=words, source_name=str(path.name), enable_wordnet=True, eager_wordnet=eager_wordnet)

    def __len__(self) -> int:
        return len(self._words)

    def contains_raw(self, word: str) -> bool:
        """Check whether uppercase word is present in the raw word list before proper-noun filtering."""
        clean = (word or "").strip().upper()
        return bool(clean) and clean in self._words

    @lru_cache(maxsize=16384)
    def is_proper_noun_or_name(self, word_upper: str) -> bool:
        """Return True if word is classified as a personal name, proper noun, place, or brand."""
        w_up = (word_upper or "").strip().upper()
        if not w_up:
            return False
        if w_up in _PRESERVE_COMMON_VOCAB:
            return False
        if w_up in _CURATED_EXCLUDED_NAMES:
            return True
        if not self._enable_wordnet or not _WORDNET_SINGLETON.ensure_loaded() or _WORDNET_SINGLETON._wn is None:
            return False

        wn = _WORDNET_SINGLETON._wn
        names_set = _WORDNET_SINGLETON._names
        w_low = w_up.lower()

        all_syns = wn.synsets(w_low)
        exact_syns = [
            s for s in all_syns if w_low in {lm.name().lower() for lm in s.lemmas()}
        ]

        # 1. WordNet knows the exact spelling strictly as named instance(s) (person, city, country, brand),
        #    unless it is also an inflected common verb/adjective/adverb (e.g. "ate" = past tense of "eat").
        has_inflected_predicate = any(
            not s.instance_hypernyms() and s.pos() in {"v", "a", "s", "r"}
            for s in all_syns
        )
        if exact_syns and all(bool(s.instance_hypernyms()) for s in exact_syns) and not has_inflected_predicate:
            return True

        # 2. Plurals of excluded names or proper instances (where plural has no distinct common lemma)
        if not exact_syns and len(w_up) >= 4 and w_up.endswith("S"):
            singular_up = w_up[:-1]
            if singular_up not in _PRESERVE_COMMON_VOCAB and singular_up in _CURATED_EXCLUDED_NAMES:
                return True
            if singular_up not in _PRESERVE_COMMON_VOCAB and singular_up in names_set:
                sing_low = singular_up.lower()
                s_exact = [
                    s for s in wn.synsets(sing_low)
                    if sing_low in {lm.name().lower() for lm in s.lemmas()}
                ]
                if not s_exact or all(bool(s.instance_hypernyms()) for s in s_exact):
                    return True

        # 3. Words in NLTK personal names corpus without strong everyday non-name usage
        if w_up in names_set:
            non_inst_exact = [s for s in exact_syns if not s.instance_hypernyms()]
            if not non_inst_exact:
                # Reject unless it inflects cleanly from a common non-name word outside names_set
                stem = wn.morphy(w_low)
                if not stem or stem.upper() in names_set or stem.upper() in _CURATED_EXCLUDED_NAMES:
                    return True
                stem_syns = [
                    s for s in wn.synsets(stem)
                    if stem in {lm.name().lower() for lm in s.lemmas()} and not s.instance_hypernyms()
                ]
                if not stem_syns:
                    return True
            else:
                cnt_common = sum(
                    lm.count()
                    for s in non_inst_exact
                    for lm in s.lemmas()
                    if lm.name().lower() == w_low
                )
                pos_set = {s.pos() for s in non_inst_exact}
                if cnt_common == 0 and not pos_set.intersection({"v", "a", "s", "r"}):
                    return True

        return False

    def is_valid_word(
        self,
        word: str,
        min_length: int = 3,
        allow_proper_nouns: bool = False,
    ) -> bool:
        clean = (word or "").strip().upper()
        if len(clean) < min_length:
            return False
        if clean not in self._words:
            return False
        if not allow_proper_nouns and self.is_proper_noun_or_name(clean):
            return False
        return True

    @lru_cache(maxsize=8192)
    def lookup_info(self, word: str) -> dict[str, str]:
        """Look up offline WordNet part of speech and concise definition."""
        clean = (word or "").strip().upper()
        if not clean or not self._enable_wordnet or not _WORDNET_SINGLETON.ensure_loaded() or _WORDNET_SINGLETON._wn is None:
            return {"part_of_speech": "", "definition": "Definition unavailable"}

        wn = _WORDNET_SINGLETON._wn
        w_low = clean.lower()
        syns = wn.synsets(w_low)
        if not syns:
            return {"part_of_speech": "", "definition": "Definition unavailable"}

        exact_non_inst = [
            s for s in syns
            if not s.instance_hypernyms() and w_low in {lm.name().lower() for lm in s.lemmas()}
        ]
        non_inst = exact_non_inst or [s for s in syns if not s.instance_hypernyms()]
        if not non_inst:
            return {"part_of_speech": "", "definition": "Definition unavailable"}

        def _score_syn(syn):
            freq = 0
            for lm in syn.lemmas():
                if lm.name().lower() == w_low:
                    freq = max(freq, lm.count())
            exact_bonus = 1 if syn in exact_non_inst else 0
            return (exact_bonus, freq, -syns.index(syn))

        best = max(non_inst, key=_score_syn)
        raw_def = str(best.definition() or "").strip()
        if not raw_def:
            return {"part_of_speech": "", "definition": "Definition unavailable"}
        pretty_def = raw_def[0].upper() + raw_def[1:]
        if not pretty_def.endswith((".", "!", "?")):
            pretty_def += "."
        pos = _POS_MAP.get(best.pos(), "")
        return {"part_of_speech": pos, "definition": pretty_def}
