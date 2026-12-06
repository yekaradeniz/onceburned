"""promise-stop: no turn that ends on "I'm now doing X" with nothing left running.

The burn: Claude writes "continuing with the remaining items" and the turn
ends. Nothing is running. The person waits, then has to ask "what is the
status?" and "are you doing anything right now?". A replay of 93 turns from
four days found 14 that ended on a promise phrase. 8 were honest (background
work was running, or the next move was explicitly the person's) and 6 were
silent stops. The rule flagged those 6 and none of the 8.

Closed phrase lists, English and Turkish. A message that says work is already
running, or that the next move is the person's, passes.
"""
import re

from .. import transcript
from ..core import Finding

ID = "promise-stop"
EVENT = "Stop"
TOOLS = ()
DEFAULT_MODE = "block"

SENTENCE_SPLIT = re.compile(r"(?<=[.!?\n])\s+")
PROMISE_EN = re.compile(
    r"\bi'?m (now )?(continuing|starting|working on|going to|about to|doing|running|building"
    r"|writing|updating|checking|fixing|implementing|testing|setting up|drafting|generating"
    r"|creating|preparing|installing|deploying|dispatching|kicking off|launching)\b"
    r"|\blet me (now )?(continue|start|do|check|fix|run|write|build|update|test|implement|dispatch)\b"
    r"|\b(i'?ll|i will) (now |next |go ahead and )?(continue|start|do|check|fix|run|write|build"
    r"|update|test|implement|dispatch|kick off)\b"
    r"|\bnow (i'?ll|i will|let'?s|starting|continuing)\b"
    r"|\bstarting now\b|\bcontinuing now\b|\bworking on it\b"
    r"|\bgoing to (continue|start|run|check|do)\b",
    re.I,
)
# Turkish uses the -yorum ending for plain present-tense states too ("biliyorum",
# "istiyorum"), so this is a closed verb list, not a grammar match.
PROMISE_TR = re.compile(
    r"\bdevam ediyorum\b|\bdevam edeceğim\b"
    r"|\bbaşlıyorum\b|\bbaşlatıyorum\b|\bbaşlayacağım\b|\bbaşlatacağım\b"
    r"|\byapıyorum\b|\byapacağım\b"
    r"|\bkontrol ediyorum\b|\bkontrol edeceğim\b"
    r"|\binceliyorum\b|\binceleyeceğim\b"
    r"|\bdüzeltiyorum\b|\bdüzelteceğim\b"
    r"|\bgüncelliyorum\b|\bgüncelleyeceğim\b"
    r"|\bhazırlıyorum\b|\bhazırlayacağım\b"
    r"|\byazıyorum\b|\byazacağım\b"
    r"|\boluşturuyorum\b|\boluşturacağım\b"
    r"|\bçalışıyorum\b|\bçalışacağım\b"
    r"|\bkoşuyorum\b|\bkoşacağım\b"
    r"|\bdeniyorum\b|\bdeneyeceğim\b"
    r"|\bgönderiyorum\b|\bgöndereceğim\b"
    r"|\btest ediyorum\b|\btest edeceğim\b"
    r"|\bçözüyorum\b|\bçözeceğim\b",
    re.I,
)
# Something is already running, or the next move is explicitly the person's.
HANDED_OFF = re.compile(
    r"\bwaiting for\b|\bwill notify\b|\bnotify(ies|d)? me\b|\bwhen it finishes\b"
    r"|\brun_in_background\b|\bis (still )?running\b|\bin the background\b"
    r"|\b(if|once|when) you (say|confirm|approve|want|give)\b"
    r"|\blet me know\b|\bwaiting (for|on) (your|his|her|their)\b"
    r"|\bbekliyorum\b|\bhaber verecek\b|\bbittiğinde\b|\btamamlandığında\b"
    r"|\bçalışıyor\b|\bsürüyor\b|\bbitince\b|\bhâlâ çalış"
    r"|\bdediğinde\b|\bdersen\b|\bderseniz\b|\bonay(ı|ını)? verirsen\b|\bonaylarsan\b"
    r"|\bistersen\b|\bsöylediğinde\b|\b[\"']?devam[\"']? de\b",
    re.I,
)


def tail(text):
    """The last two sentences of a message, code removed."""
    sentences = [s for s in SENTENCE_SPLIT.split(transcript.prose(text).strip()) if s.strip()]
    return " ".join(sentences[-2:])[-300:]


def promises_unstarted_work(text):
    end = tail(text)
    if not end or not (PROMISE_EN.search(end) or PROMISE_TR.search(end)):
        return False
    return not HANDED_OFF.search(end)


def check(ctx):
    text, _turn = transcript.last_message(transcript.steps(ctx.transcript_path))
    if not text or not promises_unstarted_work(text):
        return None
    if transcript.background_work_pending(ctx.transcript_path):
        return None
    return Finding(
        "this message ends mid-promise and nothing is running in the background to finish "
        "it, so the person will wait for work that is not happening. Either do the work now "
        "and report what you found, or say plainly that you stopped and what is left. A "
        "message that says something is already running, or that the next move is theirs, "
        "passes.\nLast line: {}".format(tail(text)[:160]),
        detail=text.strip()[-200:])
