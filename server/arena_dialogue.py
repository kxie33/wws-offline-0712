# coding: utf-8
"""Offline battle dialogue. Only the locally recognised topic survives input."""
from __future__ import unicode_literals
import re


# Each exchange keeps its subject, even when the responding pilot changes.
TOPICS = {
    'tea': (
        ('我先回港泡茶了，谁要一杯？','我去倒杯水，你们慢慢打啊。','我去泡壶茶，你们喝什么？'),
        ('给我留一杯，不加糖。','等会儿，我这边还没打完呢。','来杯热的，刚才紧张得手凉。','帮我也倒一杯，谢了啊。')),
    'yard': (
        ('这船才修好，又得送回去了。','这回船厂又要加班了。','上次的修理费还没付完呢。','今天光修船了。'),
        ('就说是海鸥撞的。','顺便帮我问问能不能打折。','跟他们说，老客户又来了。','先别结账，等我们回来一起算。')),
    'seats': (
        ('行了，我去观战了。','我把镜头切过来了，你们继续。','我先坐板凳了，接下来就看你们的。','切到你这儿了，别紧张啊。'),
        ('坐稳了，精彩的还在后头。','别盯着我看啊，压力好大。','记得挑个好看的角度。','那你帮我看看这轮落哪儿了。')),
    'next': (
        ('下一把我想换艘船。','下把开个跑得快的，打不过还能溜。','这船我开不明白，下把换一艘。'),
        ('试试开我的？','哈哈，下把咱换条线走吧。','不用换，下次咱俩走一边。','那我下局还给你留个位置。')),
    'camera': (
        ('刚才有谁截图了？','刚才那一幕，有人录下来吗？','有回放吗？我得再看一遍。'),
        ('光顾着看了，忘按了。','你确定想再看一遍？','我这边镜头全是水柱。','回港翻翻录像吧。')),
    'watch': (
        ('还没结束，剩下的看你们了。','我先下班，你们加油。','我没了，靠你们了。','你们打，我再看会儿。'),
        ('收到，交给我们。','别急着走，结局还没定呢。','先别退啊，还有得打。','这边还顶得住。')),
    'torpedo': (
        ('我还以为能从那俩雷中间钻过去呢。','躲过了第一排，后面居然还有。','差一点啊，就差个船尾。','这雷怎么刚好蹭到我船尾啊。'),
        ('我看着都替你打舵了。','我都以为你躲过去了。','我也老是盯着第一条看。','这谁躲得开啊。')),
    'fire': (
        ('火灭了，船也没了。','就差几秒损管就好了。','刚灭完又给我点上了。','早知道留一手损管了。'),
        ('回港我送你俩灭火器。','这火看得我都想按损管了。','这火点得也太勤了。')),
    'flood': (
        ('损管还没转好就淹没了。','这下真去喂鱼了。','刚修好，又进水了。'),
        ('这进水掉血也太快了。','这回真得上坞了。','别忘了把鱼带回去。')),
    'ram': (
        ('刹不住了，真刹不住了。','我往左，他也往左……','没想到最后是撞上的。'),
        ('下次记得留条航道。','你俩还挺有默契。','真是贴脸打啊。')),
    'bomb': (
        ('下把我得贴着防空船走。','这一轮炸得也太准了吧。','光顾看海面，忘记天上了。'),
        ('我也怕这飞机来找我。','下回咱们把防空圈叠起来。','那波飞机确实难缠。')),
    'guns': (
        ('一轮就把我送走了？','我就露了这么一下侧面啊。','舵都打满了，还是没扭开。','早知道刚才就不转了。'),
        ('看得我手都按到舵上了。','下把咱俩一起走吧。','这个角度确实难躲。','换我也够呛。')),
}
GENERAL = ('tea','yard','seats','next','camera','watch')
CAUSE = dict(ship='torpedo',airTorpedo='torpedo',torpedo='torpedo',bomb='bomb',
             ram='ram',fire='fire',flood='flood',mainAP='guns',mainHE='guns',
             secondaryHE='guns',secondaryAP='guns')

ROLE_REPLIES = {
    'escort': ('侧面我帮你看着。','我跟着你走。'),
    'sniper': ('我找机会补一轮。','我在后面盯着呢。'),
    'scout': ('前面我去探探。','我去前面点灯。'),
    'torpedo': ('等我找个好角度送一排雷。','我再找找放雷的机会。'),
    'rush': ('放心，我不硬冲。','好，我这回悠着点。'),
    'hunter': ('对面驱逐我盯着。','我先留意小船。'),
    'kite': ('行，我往回扭一点。','我拉开点打。'),
    'push': ('看我找机会往前压。','等个机会就往前顶。'),
    'line': ('放心，我跟着大部队。','我跟队友一起打。'),
}

KEYWORDS = (
    ('memory',('上次','上局','上一局','上把','上一把','还记得','战绩')),
    ('thanks',('谢谢','多谢','谢啦','感谢','辛苦了','谢了')),
    ('sorry',('抱歉','对不起','不好意思','我的锅','我的错')),
    ('luck',('祝好运','祝大家好运','加油','好运','冲鸭')),
    ('praise',('漂亮','厉害','牛啊','牛逼','打得好','打得不错','好炮','干得好','666')),
    ('hello',('你好','大家好','早上好','晚上好','午安','在吗','有人吗','哈喽','嗨')),
    ('laugh',('哈哈','笑死','绷不住')),
    ('gg',('打得真好','下局见','下把见','打得精彩')),
)
WORDS = {'hi':'hello','hello':'hello','hey':'hello','thanks':'thanks','ty':'thanks',
         'thx':'thanks','sorry':'sorry','sry':'sorry','gl':'luck','glhf':'luck',
         'gg':'gg','wp':'praise','nice':'praise','lol':'laugh','ggwp':'gg'}
ANSWERS = {
    'hello': ('在啊，咋了？','在呢在呢。','来了，咱走哪边？','嗨，这把一起走？'),
    'thanks': ('不客气。','顺手的事。','小事儿。','客气啥。'),
    'sorry': ('没事，继续打。','没事没事。','问题不大，还能打。','谁都有手滑的时候。'),
    'luck': ('也祝你好运！','加油，稳着来。','祝这把散布好点！','借你吉言！'),
    'praise': ('哈哈，手感来了。','这波配合得舒服。','你也不赖啊。','哈哈，蒙对了。'),
    'laugh': ('哈哈哈。','我也没忍住。','你这么一说我也乐了。'),
    'gg': ('打得过瘾！','有机会再来一局。','辛苦了，下把见。','这把打得挺爽。'),
}


# Match a whole team message. A question, quotation or negated order must not
# spend a consumable or redirect an ally's guns.
ORDERS = {
    '掩护我': 'cover', '支援我': 'cover', '请求支援': 'cover',
    '给我拉烟': 'smoke', '请求烟幕': 'smoke', '给我封烟': 'smoke',
    '取消集火': 'cancel', '自由开火': 'cancel',
    '集火谁': 'status', '集火目标': 'status', '正在集火谁': 'status',
    '这局战绩怎么样': 'sitrep', '报个状态': 'sitrep', '还剩多少血': 'sitrep',
    '指令帮助': 'help',
}
FOCUS = {
    '驱逐': 'Destroyer', '驱逐舰': 'Destroyer', 'dd': 'Destroyer',
    '巡洋': 'Cruiser', '巡洋舰': 'Cruiser', '战列': 'Battleship', '战列舰': 'Battleship',
    '航母': 'AirCarrier', '航空母舰': 'AirCarrier',
    '最近': 'nearest', '最近的敌舰': 'nearest', '残血': 'weak',
}
CLASSES = {'Destroyer':'驱逐舰','Cruiser':'巡洋舰','Battleship':'战列舰','AirCarrier':'航母'}
REPORTS = {
    'help':'队聊可发「集火驱逐」「集火最近」「集火残血」「掩护我」「给我拉烟」「集火谁」「取消集火」「报个状态」。',
    'cancel':'行，各打各的。',
    'idle':'现在没集火，各自挑着打呢。',
    'smoke':'烟给你拉了，慢点，别冲出去。',
    'screened':'你已经在烟里了，先省一个吧。',
    'no_smoke':'这会儿没人能给你铺烟。',
    'no_contact':'还没看到你说的那艘。',
    'no_threat':'你那边 12 公里内暂时没看到人。',
    'unavailable':'看到了，不过我们这边暂时都打不到。',
}


def order(text):
    line=text.strip().rstrip('！!。').strip().lower()
    action=ORDERS.get(line.rstrip('?？'))
    if action and (action in ('status','sitrep') or line in ORDERS):
        return action,None
    if line.startswith('集火'):
        target=FOCUS.get(line[2:].strip())
        if target:
            return 'hunt',target


def report(result,species,km):
    if species is None:
        return REPORTS[result]
    label=CLASSES.get(species,'敌舰')
    if result=='status':
        return '在打那艘%s，离你 %.1f 公里左右。' % (label,km)
    return '行，先打离你 %.1f 公里那艘%s。' % (km,label)


def topic(text):
    text=text.strip().lower()
    if not text or text.startswith(('/', '!', 'cheat_')):
        return None
    for kind,phrases in KEYWORDS:
        if any(p in text for p in phrases):
            return kind
    return next((WORDS[w] for w in re.findall('[a-z0-9_]+',text) if w in WORDS),None)
