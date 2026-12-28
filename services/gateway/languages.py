"""Optional language assistance for explicitly requested live analysis only."""
import asyncio
import re

from fastapi import HTTPException

from services.director.performance import HINDI, WORD, hindi_spans, speech, particles
from services.gateway import tools
from services.policy import LANGUAGES, remaining_requests
from services.director.performance import SCRIPT, SCRIPTS


# The model can select source spans, never write the spoken words. Restrict
# ambiguous choices to known Roman Hindi and keep cast names out of requests.
VOCABULARY = HINDI | set("""chai chahta chahti chaahte kar karna karte karungi karunga
karenge karoge karega padega chaahiye chahiye pata mujko
dekh dekho dekha dekhi dekhna dekhte sun suniye aana aaunga aaungi aaoge aate
jana jaate jaati jata jaata jaenge jaayenge jayenge jaunga jaungi tumhein
humne apne apna apni humara hamara humari hamari aapka aapke aapki tumhare
tere tera teri tu tujhe tujhse mil milna milenge milti milo bolo bol bolna bata
batana bataana kaisa kaisi kaha kahaan kabhi shaam shayad subah
raat samay ab tab jab tak baad pe paas bahar andar saath bina liye wala wali
wale toh aur ya kyunki agar phir fir varna warna magar hain hoon ho jaaye hote
hoti hota gye gaye hui hua gya nhi nai
paani khana kha khaana bachche maa papa beta bhaiya acha badhiya acchi achhi
khush darr dard yaad kar sakta sakti sakte zyada thodi thoda zaroor tayyar
intezaar zarurat baat baatein kaam din mil gaya samjha samjhi samjhe baje
padhna padh lo dena de lena le yahan yahaan wahan wahaan
ye wo iss usse isse unko unhone usne maine ne""".split())

# Isolated Roman words can sound like English homographs to a transliterator.
# These spellings apply only after contextual selection and name protection.
SPELLING = {"main": "मैं", "mein": "में", "hoon": "हूँ", "hun": "हूँ",
            "nahi": "नहीं", "nahin": "नहीं", "nhi": "नहीं", "haan": "हाँ",
            "kahan": "कहाँ", "kahaan": "कहाँ", "kyun": "क्यों", "kyu": "क्यों",
            "hai": "है", "hain": "हैं", "toh": "तो", "achha": "अच्छा"}


def selected_words(text, phrases, names):
    cursor = 0
    for phrase in phrases:
        if not re.fullmatch(r"[A-Za-z]+(?:\s+[A-Za-z]+)*", phrase):
            continue
        found = re.compile(r"(?<![\w'’])" + re.escape(phrase) + r"(?![\w'’])").search(text, cursor)
        if not found:
            continue
        cursor = found.end()
        for token in WORD.finditer(text, found.start(), found.end()):
            word = token[0].lower()
            if word in VOCABULARY and word not in names and not token[0].isupper():
                yield token


async def convert_selected(rows, query, body):
    # Batch and deduplicate only within this analysis. Map back by offset so
    # repeated words, literal punctuation and original whitespace survive.
    words = list(dict.fromkeys(token[0].lower() for _, _, tokens in rows for token in tokens))
    converted = {}
    while words:
        stop = 1
        size = len(words[0])
        while stop < len(words) and size + 1 + len(words[stop]) <= 1000:
            size += 1 + len(words[stop])
            stop += 1
        batch, words = words[:stop], words[stop:]
        reply = await query("/transliterate", " ".join(batch),
                            source_language_code="en-IN", target_language_code="hi-IN")
        if reply is None:
            body["language_fallback"] = True
            break
        values = reply["transliterated_text"].split()
        if len(values) != len(batch) or any(not re.fullmatch(r"[ऄ-हक़-ॡ][ऀ-ॣ]*", value)
                                            or len(value) > 4 * len(word)
                                            for word, value in zip(batch, values)):
            raise ValueError
        converted.update((word, SPELLING.get(word, value)) for word, value in zip(batch, values))
    for block, text, tokens in rows:
        for token in reversed(tokens):
            value = converted.get(token[0].lower(), token[0])
            text = text[:token.start()] + value + text[token.end():]
        if len(text) <= 10000 and converted:
            block.update(pronunciation=text, language_hint="hi-IN", hindi_hi=[])


# Require two distinct words outside the cast before asking language ID.
ROMAN = {
    "bn-IN": "nomoshkar namaskar ami tumi apni kemon acho achho achen bhalo achi aami valo",
    "ta-IN": "vanakkam naan neenga nalla irukken irukkinga eppadi enakku romba nandri",
    "te-IN": "namaskaram nenu meeru ela unnaru unnanu bagunnanu baagunnanu",
    "gu-IN": "kem cho tame majama maja chho chhu mane aabhar",
    "kn-IN": "namaskara naanu neevu hegiddira chennagiddini iddini dhanyavadagalu",
    "ml-IN": "namaskaram njan ningal engane undu sukham sukhamaano aanu nanni",
    "mr-IN": "namaskar tumhi kase kashi aahat aahes mala aahe ahe majha",
    "pa-IN": "sat sri akaal akal tusi kive kiven kiddan veere changa",
    "od-IN": "namaskar apana kemiti achhanti achha mu bhala achhi",
}


def roman_candidates(text, names):
    words = {w.lower() for w in WORD.findall(text) if not w.isupper()} - names
    return {code for code, vocabulary in ROMAN.items()
            if len(words.intersection(vocabulary.split())) >= 2}


async def enrich(body, request):
    # Per-analysis cache only. Never share script fragments across sessions.
    blocks = body["blocks"]
    names = {word.lower() for block in blocks for word in WORD.findall(block["speaker"] or "")}
    rows, legacy, roman = [], [], []
    for block in blocks:
        hint = block.pop("language_hint", None)
        phrases = block.pop("hindi_phrases", None)
        text, _ = speech(block["text"], block["speaker"])
        native = {SCRIPTS[(ord(ch)-0x900)//128] + "-IN" for ch in SCRIPT.findall(text)}
        candidates = native or roman_candidates(text, names)
        if len(candidates) > 1:
            body["language_fallback"] = True
            continue
        if candidates and "hi-IN" not in candidates:
            code = next(iter(candidates))
            if (native or hint == code) and code in LANGUAGES:
                block["language_hint"] = code
            elif not native:
                roman.append((block, text, code))
            continue
        if native and hint in ("mr-IN", "hi-IN"):
            block["language_hint"] = hint
            if hint == "mr-IN" or not phrases:
                continue
        if phrases is None:
            legacy.append(block)
            continue
        text = particles(text, block.get("hindi_hi", ()))
        tokens = list(selected_words(text, phrases, names))
        if tokens:
            rows.append((block, text, tokens))
        elif re.search(r"[\u0900-\u097f]", text):
            legacy.append(block)
    capacity = min(4, (await asyncio.to_thread(remaining_requests) or 0) - len(blocks))
    if capacity <= 0:
        if rows or roman:
            body["language_fallback"] = True
        return
    cache = {}

    async def query(path, text, **options):
        nonlocal capacity
        key = (path, text)
        if key not in cache:
            if capacity <= 0 or await request.is_disconnected():
                return None
            capacity -= 1
            cache[key] = await tools.submit(client, path, json={"input": text, **options})
        return cache[key]

    try:
        async with asyncio.timeout(15), tools.provider() as client:
            await convert_selected(rows, query, body)
            for block, text, expected in roman:
                result = await query("/text-lid", text[:1000])
                lang = result and result.get("language_code")
                if lang == "or-IN":
                    lang = "od-IN"
                if lang == expected and lang in LANGUAGES and result.get("script_code") == "Latn":
                    block["language_hint"] = lang
                else:
                    body["language_fallback"] = True
            for block in legacy:
                text, _ = speech(block["text"], block["speaker"])
                # Devanagari is shared by Marathi and Hindi. Roman script can
                # interleave English, Hindi and fillers in a single sentence.
                text = particles(text, block.get("hindi_hi", ()))
                spans = hindi_spans(text)
                if not spans and not re.search(r"[\u0900-\u097f]", text):
                    continue
                result = await query("/text-lid", text[:1000])
                if result is None:
                    continue
                lang, script = result.get("language_code"), result.get("script_code")
                if lang == "en-IN" and script == "Latn" and spans:
                    # The dominant language can mask a Hindi clause. Check
                    # just that clause before permitting any script change.
                    start, end = max(spans, key=lambda pair: pair[1] - pair[0])
                    if len(text[start:end].split()) >= 2 and end - start <= 1000:
                        clause = await query("/text-lid", text[start:end])
                        if clause:
                            lang, script = clause.get("language_code"), clause.get("script_code")
                if lang not in ("hi-IN", "mr-IN") or script not in ("Latn", "Deva"):
                    continue
                block["language_hint"] = lang
                if lang != "hi-IN":
                    continue
                normalized = text
                for start, end in reversed(spans):
                    fragment = text[start:end]
                    if len(fragment) > 1000:
                        continue
                    response = await query("/transliterate", fragment,
                                           source_language_code="en-IN", target_language_code="hi-IN")
                    if response is None:
                        continue
                    value = response["transliterated_text"].strip()
                    if (not re.fullmatch(r"[\u0900-\u0963 ]+", value)
                            or len(value.split()) != len(fragment.split()) or len(value) > 4 * len(fragment)):
                        raise ValueError
                    normalized = normalized[:start] + value + normalized[end:]
                if normalized != text and len(normalized) <= 10000:
                    block.pop("hindi_hi", None)
                    block["pronunciation"] = normalized
    except (HTTPException, TimeoutError, ValueError, KeyError, AttributeError, TypeError):
        body["language_fallback"] = True
