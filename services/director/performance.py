"""Conservative local direction. Authored spans are never replaced."""
import re

from services.policy import EMOTIONS

# Only plain, bounded notes qualify. Leave malformed markup to the gateway guard.
STAGE = re.compile(r"\[([^\[\]<>\x00\r\n]{1,160})\]")
ALIASES = {
    "whispering": "whisper whispers whispered whispering whisperingly wisper wispers wispering whispher whisphers whispring whispears whsipers whispres whisppers",
    "softly": "soft softly hushed softley", "quietly": "quiet quietly",
    "angry": "angry angrily furious furiously irritated enraged",
    "shouting": "shout shouts shouting shouted yell yells yelling scream screams screaming",
    "laugh": "laugh laughs laughing laughed giggles giggling chuckling chuckles chuckle",
    "sigh": "sigh sighs sighing sighed", "crying": "cry cries crying sobs sobbing",
    "cough": "cough coughs coughing", "pause": "pause pauses pausing silence beat",
    "fear": "fear fearful afraid scared frightened terrified",
    "confused": "confused puzzled bewildered", "nervously": "nervous nervously nervosly nervouslyy anxiously anxious",
    "slowly": "slow slowly measured", "quickly": "quick quickly fast rapidly",
    "sad": "sad sadly sorrowful tearful tearfully hurt", "happy": "happy happily joyful cheerfully amused excited excitedly playfully",
    "calmly": "calm calmly", "gently": "gentle gently", "hesitantly": "hesitant hesitantly",
    "thoughtfully": "thoughtful thoughtfully", "reassuringly": "reassuring reassuringly",
    "frustrated": "frustrated", "neutral": "neutral",
}
CUES = {word: key for key, words in ALIASES.items() for word in words.split()}
CUES.update({word: word for word in "firmly shocked proudly professional kindly surprised confidently warmly seriously worried".split()})
TOKEN = re.compile(r'''“[^”]*”|"[^"]*"|‘[^’]*’|(?<!\w)'[^']*'|''' + STAGE.pattern + r"[ \t]*", re.I)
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
        note = match[1].strip()
        before = text[:match.start()]
        trailing = match[0].partition("]")[2]
        # Bracketed words explicitly read aloud are literals, like quoted examples.
        if re.search(r"\b(?:say|spell|read|type|write|print|word|label|press|called|named|code|key|text)\s+$",
                     before, re.I):
            return note + trailing
        if not note:
            return match[0]
        words = re.findall(r"[a-z]+", note.lower())
        controls = [CUES[word] for word in words if word in CUES]
        if not controls:
            # Keep numeric references in prose.
            if note.isdecimal():
                return note + trailing
            cues.append("review: " + note)
        elif re.search(r"\b(?:no|never|not|without|don't)\b", note, re.I):
            cues.append("review: " + note)
        else:
            cues.extend(controls)
            if "pause" in controls:
                return "…" + trailing
        left, right = before[-1:], text[match.end():match.end()+1]
        return " " if left.isalnum() and right.isalnum() else ""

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
    explicit = {"whispering": "whisper", "shouting": "shout", "crying": "sad", "frustrated": "angry",
                "angry": "angry", "sad": "sad", "happy": "happy", "fear": "fear",
                "neutral": "neutral", "confused": "confused"}
    sounds = {"laugh": "LAUGH", "crying": "CRY", "sigh": "SIGH", "cough": "COUGH"}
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
    measured = any(c in {"calmly", "thoughtfully", "hesitantly", "nervously", "slowly", "reassuringly"} for c in cues)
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
