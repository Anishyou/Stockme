"""The words the chat knows, and how a message is cut into them."""

import re
import unicodedata
from dataclasses import dataclass

# Every word or phrase with a meaning, under the letter that stands for it in the shapes
# of understand.py. A word that is missing here stops the whole message, so only add one
# that cannot turn the meaning of a sentence around.
PHRASES = {
    "": "please|plz|pls|kindly|thanks|thank you|hi|hello|hey|hi there|hello there|hey there|"
    "good morning|good evening|help|help me|ok|okay|yes|now|also|lets|let us|my|our|i want to|"
    "we want to|id like to|i would like to|i need to|make a lineup|make me a lineup|"
    "make a team|make me a team",
    "K": "actually|sorry|oops",  # Takes back what was said before, so only at the very start.
    "Q": "what|whats|why|how|who|when|where|which|is|are|was|were|am|does|did|should|would|"
    "will|can|could|may|might",
    "D": "do",  # "Do SAP" is a request, all else that begins with it a question.
    "P": "can you|could you|would you|will you|can we|could we|can i have|can i get|"
    "could i have|could i get",
    "y": "research|analyse|analyze|investigate|examine|study|check|look at|look into|forecast|"
    "predict|a forecast for|do a forecast|make a forecast|make me a forecast|set up|"
    "a lineup for|draft a lineup for|make a lineup for|make me a lineup for|"
    "create a lineup for|set up a lineup for|a team for|make a team for|make me a team for|"
    "set up a team for",
    "Y": "what about|how about",
    "k": "earnings|next earnings|report|next report|earnings report|next earnings report|stock|"
    "shares|next quarter|before it reports|before its report|before earnings",
    "=": "use|with|have|want|i want|need|i need|id like|i would like|include|make it|give me|"
    "go with|try|using|run with|lets do|let us do",
    "s": "set|change|switch|move|put|bring|upgrade",
    "+": "add|plus",
    "-": "remove|delete|drop|cut|get rid of|take out|take away",
    "x": "without|no|neither",
    # The same as a verb. "Skip news and 2 judges" can leave out both, "no news and 2 judges" not.
    "X": "skip|exclude|excluding|omit|leave out|dont use|do not use|dont want|i dont want|"
    "do not want|i do not want|dont need|i dont need|dont include|do not include",
    "Z": "dont|do not",  # Not known what is left then, so no shape has it.
    "L": "leave|take",
    "O": "out|away",
    "u": "raise|increase",
    "d": "reduce|lower|decrease",
    "e": "more|extra|additional",
    "l": "fewer|less",
    "o": "another",
    "r": "back|again|back in|back again|back to team|back in team|back into team",
    "t": "to|down to",
    "b": "by",
    "f": "for|as",
    "n": "on|uses|run on|runs on|running on|should use|should run on",
    ":": "should be",
    "w": "model|models",
    "v": "all|everyone|everybody|all agents|every agent|all roles|all of them",
    "q": "rest|others|other agents|other roles|everyone else|everybody else|all others",
    "j": "only|just",
    "z": "nobody else|noone else|no one else|nothing else",
    "g": "single agent|a single agent|one agent|1 agent|just one agent|only one agent|"
    "just a single agent|only a single agent|one agent alone|1 agent alone|a single agent alone|"
    "one model alone|1 model alone|a model alone|a single model alone|just one model alone|"
    "only one model alone|one model on its own|a single model on its own|one model by itself",
    "!": "start|start it|start run|start a run|launch|launch it|go|go ahead|run|run it|"
    "run a forecast|run forecast|save it|confirm",
    "A": "a|an",
    "&": "and",
    "|": "or|nor",
    "B": "but",
    ";": "then",  # Starts something new. Unlike a comma, it never goes on with a list.
}


WHO = ("analyst", "analysts", "agent", "agents")


def _analysts(*kinds: str) -> str:
    """Such as "news analyst", which many call "news agent"."""
    return "|".join(f"{kind} {who}" for kind in kinds for who in WHO)


ROLES = {
    "filings": f"filings|filing|{_analysts('filings', 'filing')}",
    "news": f"news|{_analysts('news')}",
    "numbers": f"numbers|{_analysts('numbers')}",
    # Never "changes" alone: "no changes" is not about this agent.
    "changes": _analysts("changes", "change"),
    "bull": "bull|bulls",
    "bear": "bear|bears",
    "judge": "judge|judges",
    "filings news numbers changes": "analyst|analysts",
}
COUNTED = """
    zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
    sixteen seventeen eighteen nineteen twenty
"""
NUMBERS = {word: n for n, word in enumerate(COUNTED.split())} | {"dozen": 12, "hundred": 100}

# What makes it a question about the share, and what one about the next report. The time spans
# are in topic.py. "SAP stock" says neither.
SHARE_SIGNS = ["share price", "stock price", "shares price"]
# Only beside a company or a span, because a run has a price as well.
PRICE_SIGNS = ["share", "price", "prices"]
UP_SIGNS = [
    *("go up", "goes up", "going up", "go down", "goes down", "going down", "it go up"),
    *("it goes up", "it go down", "rise", "rises", "it rise", "fall", "falls", "it fall"),
    *("go higher", "go lower", "close higher", "close lower", "be up", "be higher", "climb"),
]
BEAT_SIGNS = [
    *("beat", "beats", "it beat", "beat estimate", "beat estimates", "beat its estimate"),
    *("beat its estimates", "beat expectations", "beat its expectations"),
]
# Left over beside a time span, one of these is a time that nobody can ask about.
TIME_WORDS = {
    *("day", "days", "week", "weeks", "month", "months", "year", "years", "today", "tomorrow"),
}

# Endings of company names. People leave them out, or write them in another way.
LEGAL = {
    **{word: word for word in ("se", "ag", "plc", "llc", "gmbh", "kgaa", "kg", "nv", "sa", "com")},
    **dict.fromkeys(("corp", "corporation"), "corporation"),
    **dict.fromkeys(("inc", "incorporated"), "incorporated"),
    **dict.fromkeys(("co", "company", "companies"), "company"),
    **dict.fromkeys(("ltd", "limited"), "limited"),
    **dict.fromkeys(("group", "holding", "holdings", "aktiengesellschaft"), "group"),
}
COUNTRIES = {"german": "DE", "germany": "DE", "american": "US", "america": "US", "usa": "US"}

# A number like 1,000 stays in one piece. Otherwise commas separate.
PIECE = re.compile(r"\d{1,3}(?:,\d{3})+(?![\w,])|[^\s,;]+|[,;]")
JOINT = re.compile(r"[-/\u2010-\u2015]|\.(?=com$)", re.IGNORECASE)
SHORTHANDS = {
    re.compile(r"(?<!\S)w/o(?:ut)?(?!\S)", re.IGNORECASE): "without",
    re.compile(r"(?<!\S)w/(?=\s|\d)", re.IGNORECASE): "with ",
    # Only as a whole message, since "make 1 judge a bear" and "do 3 judges ..." go on otherwise.
    re.compile(r"^(?:do|make)(?= \d+ (?:judge|bull|bear)s?$)", re.IGNORECASE): "use",
    re.compile(r"(?<!\S)(\d+)(?=(?:judge|bull|bear)s?\b)", re.IGNORECASE): r"\1 ",
}
OPENING, CLOSING = (
    "\"'([{*_`\u201c\u2018\u201e\u00ab",
    "\"')]}*_`\u201d\u2019\u201c\u00bb.!?:\u2026",
)
LETTERS = str.maketrans({"\u00f8": "o", "\u0142": "l", "\u00e6": "a", "\u0153": "o"})
UMLAUTS = re.compile("([aou])e")


@dataclass
class Token:
    raw: str
    word: str  # As plain() makes it, so that spellings can be compared.
    ticker: str | None = None  # Set if a ticker could start here,
    ticker_tokens: int = 1  # which can be cut in two, such as BRK-B.
    marked: bool = False  # Written as $ABC, so it can only be a ticker.

    @property
    def is_model(self) -> bool:
        return len(self.raw) > 1 and ":" in self.raw

    @property
    def owner(self) -> str:
        """'example' in "Example's"."""
        return self.word[:-1] if self.raw.lower().endswith(("'s", "\u2019s")) else self.word


def plain(word: str) -> str:
    """Without case, accents and dots. 'Münchener', 'Muenchener' and 'Munchener' become one."""
    parts = unicodedata.normalize("NFKD", word.casefold().translate(LETTERS))
    return UMLAUTS.sub(r"\1", "".join(letter for letter in parts if letter.isalnum()))


def tokenize(text: str) -> list[Token]:
    """Words, and as tokens of their own: , ; : ? and the end of a sentence."""
    text = text.strip().replace("\n", " ; ")
    for shorthand, words in SHORTHANDS.items():
        text = shorthand.sub(words, text)
    tokens: list[Token] = []
    for piece in PIECE.findall(unicodedata.normalize("NFKC", text).replace("=", " : ")):
        bare = piece.lstrip(OPENING).rstrip(CLOSING)
        # "Judges >= 3" or "- 2 judges" must not become "judges: 3" and "2 judges".
        odd = any(unicodedata.category(letter) == "Sm" for letter in bare)
        if bare == "-" and not tokens:
            tokens.append(Token(bare, ""))
            continue
        if odd or bare == "&" or any(letter.isalnum() for letter in bare):
            tokens += _cut(bare)
        mark = _mark(piece, bare)
        if mark:
            tokens.append(Token(mark, ""))
    # "The" says nothing, wherever it stands.
    return [token for token in tokens if token.word != "the"]


def _mark(piece: str, bare: str) -> str:
    if piece in (",", ";"):
        return piece
    if piece in ("-", "\u2013", "\u2014"):
        return ";"
    behind = piece[len(piece.rstrip(CLOSING)) :]
    # The dot of "J.P. Morgan" and "Inc." does not end a sentence.
    short = "." in bare or len(bare) == 1 or plain(bare) in LEGAL
    if "?" in behind:
        return "?"
    if "!" in behind or ("." in behind and not short):
        return "."
    return ":" if ":" in behind else ""


def _cut(piece: str) -> list[Token]:
    """One piece between spaces is often one word, but 'bull/bear' and 'AT&T' are more."""
    before, colon, after = piece.partition(":")
    if colon and before and plain(before) in ("judges", "bulls", "bears"):
        return [*_cut(before), Token(":", ""), *_cut(after)]
    if colon or (piece[0] in "-+" and len(piece) > 1):
        return [Token(piece, "")]  # A model, or a number such as -3 that makes no sense here.
    if piece[0] == "$":
        return [Token(piece, "", ticker=piece[1:].upper(), marked=True)]
    parts = [part for part in JOINT.split(re.sub("[&+]", "-and-", piece)) if part]
    # In capitals it is the country, while "us" is an ordinary word.
    tokens = [Token(part, "usa" if part == "US" else plain(part)) for part in parts]
    ticker = re.sub("['\u2019]s$", "", piece)
    if ticker.isupper():
        tokens[0].ticker, tokens[0].ticker_tokens = ticker, len(tokens)
    return tokens


def _by_words(phrases: dict[str, str]) -> dict[tuple[str, ...], str]:
    return {
        tuple(plain(word) for word in phrase.split()): letter
        for letter, listed in phrases.items()
        for phrase in listed.split("|")
    }


LETTER_OF = _by_words(PHRASES)
ROLE_OF = _by_words(ROLES)

# None of these is taken for a ticker or a company on its own, though many are one:
# A, ALL, IT, ON, NOW. With a dollar sign they are: $ALL.
OTHERS = """
    about after again ahead ai any api back be been before best big budget cheap coming cost de
    during eps eur fast first free from good great had has he her his i if in instead it its key
    last live low main man me most much new nice not of off old one open order over own people play
    real same see she so some stop sure team than that their them there these they this time true
    two up us usd very was way we well whether within you your
"""
ORDINARY = frozenset(
    {word for phrase in (*LETTER_OF, *ROLE_OF) for word in phrase}
    | {
        plain(word)
        for phrase in (*SHARE_SIGNS, *PRICE_SIGNS, *UP_SIGNS, *BEAT_SIGNS)
        for word in phrase.split()
    }
    | TIME_WORDS
    | {plain(word) for word in OTHERS.split()}
    | NUMBERS.keys()
    | LEGAL.keys()
    | COUNTRIES.keys()
    | {"the"}
)


def is_ordinary(word: str) -> bool:
    return word in ORDINARY or word.isdecimal() or not word
