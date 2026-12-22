"""Text normalisation shared by the checks: invented numbers, dates and times must not look like changes."""
import re

_MONTHS = r'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'
_DAYS = r'mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|today|yesterday|tomorrow'
_RE_DAY = re.compile(r'\b(?:%s)\b\.?' % _DAYS)
_RE_MONTH = re.compile(r'\b(?:%s)\b\.?' % _MONTHS)
_RE_NUM = re.compile(r'\d+')
_RE_RUN = re.compile(r'#(?:[\s.,:/+\-–]*#)+')


def label(text):
    """'Wednesday 12 March, 16:23' -> '<day> # <month>, #'. Case and spacing are ignored."""
    t = ' '.join((text or '').split()).lower()
    t = _RE_DAY.sub('<day>', t)
    t = _RE_MONTH.sub('<month>', t)
    t = _RE_NUM.sub('#', t)
    t = _RE_RUN.sub('#', t)
    return t.strip()


def has_words(normalised):
    """False for labels that are only data ('#', '#%', '<day> #'): they say nothing about what the screen offers."""
    bare = normalised.replace('<day>', '').replace('<month>', '')
    return len(re.findall(r'[^\W\d_]', bare)) >= 2
