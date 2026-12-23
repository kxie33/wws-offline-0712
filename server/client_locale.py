# coding: utf-8
"""Read the 1219756 client's language preferences without touching preferences.xml."""
from __future__ import unicode_literals
import gettext
import os
from xml.etree import ElementTree as ET

from native_bootstrap import ROOT

BUILD = os.path.join(ROOT,'client','bin','1219756')
MODS = 'res_mods/0.7.12.0'
PREFERENCES = os.path.join(BUILD,'preferences.xml')


def _read(path, tags):
    try:
        root = ET.parse(path).getroot()
    except (IOError, OSError, ET.ParseError):
        return ''
    for tag in tags:
        value = (root.findtext(tag) or '').strip().lower().replace('-','_')
        if value and value.replace('_','').isalpha() and len(value)<=8:
            return value
    return ''


def language():
    value = _read(PREFERENCES, ['.//ui/locale'])
    if value:
        return value
    for root in (MODS,'res'):
        value = _read(os.path.join(BUILD,root,'locale_config.xml'),['locale_id'])
        if value:
            return value
    return 'zh_cn'


def speech():
    # National and commander voice mods select a speaker, not one language.
    return _read(PREFERENCES, ['.//sound/voice_language','.//sound/voiceLanguage',
                              './/sound/language','.//sound/voice_mod'])


def translations(locale):
    messages = None
    seen = set()
    for lang in (locale,'en','zh_cn'):
        if lang in seen:
            continue
        seen.add(lang)
        for root in (MODS,'res'):
            path = os.path.join(BUILD,root,'texts',lang,'LC_MESSAGES','global.mo')
            if not os.path.isfile(path):
                continue
            with open(path,'rb') as stream:
                table = gettext.GNUTranslations(stream)
            if messages is None:
                messages = table
            else:
                messages.add_fallback(table)
            break
    return messages or gettext.NullTranslations()
