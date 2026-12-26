"""Conservative local direction. Authored spans are never replaced."""
import re

from services.policy import EMOTIONS

# Only recognized stage directions become notes. Quoted literals are handled first.
STAGE = re.compile(
    r"\[\s*(softly|angrily|whispering|laughs?|pause|sighs?|sadly|happily|shouting|crying|coughs?|"
    r"calmly|nervously|amused|firmly|shocked|thoughtfully|frustrated|hurt|reassuringly|chuckles?|"
    r"proudly|professional|kindly|surprised|cheerfully|excitedly|playfully|quietly|confidently|"
    r"warmly|gently|seriously|anxiously|hesitantly|slowly|quickly|worried|excited|angry|sad|happy)\s*\]", re.I)

TOKEN = re.compile(r'''“[^”]*”|"[^"]*"|‘[^’]*’|(?<!\w)'[^']*'|''' + STAGE.pattern, re.I)
SCRIPT = re.compile(r"[\u0900-\u0d7f]")
SCRIPTS = ("hi", "bn", "pa", "gu", "od", "ta", "te", "kn", "ml")
# Conservative span selection protects English words, names and vocal fillers.
HINDI = set("""namaste arre arey arrey haan han nahi nahin kya kyun kyu kaise kahan
kab kaun mera meri mere tum tumhe tumhara tumhari tumse main mujhe hum ham aap
hai hain ho hoon hun tha thi theek thik ji yaar accha achha acha chalo karo
raha rahi rahe jao aao abhi bahut bohot jaldi gaya gayi jaana
aaj kal yeh woh bhi toh lekin bilkul bas suno ruko mat daro kuch sach
phir milte dhanyavaad shukriya dil pyaar ghar ka ki ke ko se mein par
chal chalte chali ja na aa aaya aayi aapko hoga hogi samajh
bolo batao tumko mujhse thoda der ruk bhai dost""".split())
AMBIGUOUS = set("main par bas han ho mat ka ki ke se ji aa na ja hum ham der hun kal".split())
ANCHORS = HINDI - AMBIGUOUS
WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")


def particles(text, indices):
    occurrences = iter(range(len(text)))
    def replace(match):
        index = next(occurrences)
        before, after = text[:match.start()], text[match.end():]
        if not re.search(r"[\w\u0900-\u097f]\s+$", before) or re.search(
                r"\b(?:say|said|saying|says|hello|wave|waved)\s+$", before, re.I):
            return match[0]
        if index in indices or re.match(r"\s+(?:toh|hai|hain|tha|thi|hoon|नहीं|तो|है|नही|nahi[n]?)\b", after, re.I):
            return "ही"
        return match[0]
    return re.sub(r"\bhi\b", replace, text, flags=re.I)


def hindi_spans(text):
    spans, start, end = [], None, 0
    for m in WORD.finditer(text):
        if m[0].lower() not in HINDI:
            start = None
            continue
        if start is None or not text[end:m.start()].isspace():
            start = m.start()
        end = m.end()
        if spans and spans[-1][0] == start:
            spans[-1] = (start, end)
        elif m[0].lower() in ANCHORS:
            spans.append((start, end))
    return spans


def language(text):
    native = SCRIPT.search(text)
    if native:
        code = SCRIPTS[(ord(native[0]) - 0x900) // 128]
        if code == "hi" and re.search(r"(?:आहे|माझे|तुम्ही|आम्ही|नाही|काय|मला)", text):
            code = "mr"
        return code + "-IN"
    return "hi-IN" if hindi_spans(text) else "en-IN"


def speech(text, speaker):
    cues = []

    def render(match):
        if not match[1]:
            return match[0].replace("[", "").replace("]", "")
        cue = match[1].lower()
        cues.append(cue)
        return "…" if cue == "pause" else ""

    spoken = TOKEN.sub(render, text).strip()
    if speaker:
        # A canonical actor can have a shorter authored label.
        from .script import labelled_speaker
        label = re.escape(labelled_speaker(spoken.lstrip("… ")) or speaker)
        if speaker == "Narrator":
            label = "(?:Narrator|Narration|कथावाचक|Scene|दृश्य|Voiceover|Voice Over|वाचक)"
        spoken = re.sub(r"^((?:…\s*)*)" + label + r"\s*(?::|\r?\n)\s*", r"\1", spoken, count=1, flags=re.I)
    return spoken.strip(), cues


def delivery(spoken, cues, direction, previous):
    explicit = {"angrily": "angry", "whispering": "whisper", "sadly": "sad",
                "happily": "happy", "shouting": "shout", "crying": "sad",
                "hurt": "sad", "frustrated": "angry", "cheerfully": "happy",
                "excitedly": "happy", "amused": "happy", "playfully": "happy",
                "excited": "happy", "angry": "angry", "sad": "sad", "happy": "happy"}
    sounds = {"chuckle": "LAUGH", "chuckles": "LAUGH", "laugh": "LAUGH", "laughs": "LAUGH", "crying": "CRY",
              "sigh": "SIGH", "sighs": "SIGH", "cough": "COUGH", "coughs": "COUGH"}
    sound = next((sounds[c] for c in cues if c in sounds), "none")
    suggestion = (direction or "").partition(":")[0].strip().lower()
    emotion = next((explicit[c] for c in cues if c in explicit), None)
    if not emotion and suggestion in EMOTIONS:
        emotion = suggestion
    hesitation = re.match(r'^[“"\s]*(?:uh+|um+|hm+)\b', spoken, re.I)
    if not emotion:
        if sound == "LAUGH" or re.search(r"\b(?:wonderful|great|hooray|khush)\b", spoken, re.I):
            emotion = "happy"
        elif re.search(r"\b(?:afraid|terrified|scared|darr)\b", spoken, re.I):
            emotion = "fear"
        elif re.search(r"\b(?:sorry|sad|miss you|udaas)\b", spoken, re.I):
            emotion = "sad"
        elif hesitation and "?" in spoken:
            emotion = "confused"
        else:
            emotion = "neutral"
    soft = any(c in {"softly", "whispering", "gently", "quietly"} for c in cues)
    measured = any(c in {"calmly", "thoughtfully", "hesitantly", "slowly", "reassuringly"} for c in cues)
    response = previous and previous.spoken.rstrip('”" ').endswith("?")
    phrasing = ("Keep the hesitation brief" if hesitation else
                "Answer the preceding question" if response else
                "Continue the thought" if previous else "Set the scene")
    note = direction or f"{emotion}: {phrasing}."
    if cues:
        note = (", ".join(cues).capitalize() + ". " + note)[:500]
    return dict(emotion=emotion, sound=sound, direction=note,
                loudness=.82 if soft else 1,
                pace=.92 if soft or measured or emotion == "sad" else
                     1.06 if emotion in ("angry", "shout") or "quickly" in cues else 1)
