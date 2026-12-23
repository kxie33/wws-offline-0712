# coding: utf-8
"""Operation announcer only. Commander and quick command voices remain native."""
from __future__ import unicode_literals
import os

import client_locale
from native_bootstrap import ROOT

FOLDER = os.path.join(ROOT,'operation_voices')
SETTING = os.path.join(ROOT,'saves','operation-voice.txt')
LANGUAGES = (('zh_cn','简体中文'),('zh_tw','繁體中文'),('en','英语（美国）'),
             ('en_gb','英语（英国）'),('en_pr','英语（海盗）'),('ja','日语'),('ko','韩语'),
             ('de','德语'),('fr','法语'),('it','意大利语'),('nl','荷兰语'),
             ('pl','波兰语'),('pt_br','葡萄牙语（巴西）'),('ru','俄语'))
ALIASES = {'zh':'zh_cn','zh_sg':'zh_cn','zh_hans':'zh_cn','zh_hant':'zh_tw',
           'jp':'ja','en_us':'en','pt':'pt_br','gb':'en_gb'}


def available():
    return [(lang,name) for lang,name in LANGUAGES if
            os.path.isfile(os.path.join(FOLDER,lang,'whale_start.wav'))]


def selected():
    try:
        with open(SETTING,'rb') as stream:
            code=stream.read(32).strip().decode('ascii','replace')
    except IOError:
        return 'auto'
    return code if code in ('auto','off') or code in dict(available()) else 'auto'


def choose(code):
    if code not in ('auto','off') and code not in dict(available()):
        raise ValueError('Unknown operation announcer')
    with open(SETTING,'wb') as stream:
        stream.write(code.encode('ascii'))


def effective(code):
    if code!='auto':
        return code
    for lang in (client_locale.speech(),client_locale.language()):
        lang=ALIASES.get(lang,lang)
        if lang in dict(LANGUAGES):
            return lang
    return 'off'


def clip(key):
    if not key or not key.replace('_','').isalnum():
        return None
    lang=effective(selected())
    if lang=='off':
        return None
    key='assault' if key=='failed' else key
    path=os.path.join(FOLDER,lang,key+'.wav')
    if os.path.isfile(path):
        return path
    # Only these two legacy files have verified Chinese event narration.
    if lang=='zh_cn' and key in ('breach','romeo'):
        original=os.path.join(ROOT,'newport_'+key+'.wav')
        if os.path.isfile(original):
            return original
    return None


def form(token):
    current=selected()
    auto=effective('auto')
    langs=available()
    names=dict(langs)
    if not langs:
        return ''
    options=[('auto','跟随客户端（'+names.get(auto,'无对应语音')+'）')]+langs+[('off','仅文字')]
    choices=''.join('<option value="{}"{}>{}</option>'.format(
        key,' selected' if current==key else '',name) for key,name in options)
    return ('<form action="/asymmetric" method="post" style="margin-top:16px">'
            '<input type="hidden" name="form" value="{}"><label>行动播报　'
            '<select name="announcer" style="font:inherit;color:white;background:#123448;padding:10px">'
            '{}</select></label><button style="width:auto;padding:10px 20px">保存语音</button>'
            '<small>只更改行动播报。没有录音的事件保留文字提示。</small></form>').format(token,choices)
