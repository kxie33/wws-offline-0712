# coding: utf-8
"""Offline battle dialogue. Only the locally recognised topic survives input."""
from __future__ import unicode_literals
import re


# Each exchange keeps its subject, even when the responding pilot changes.
TOPICS = {
    'tea': (
        ('我先回港泡茶了，谁要一杯？','回去烧水，有人喝茶吗？','我去泡壶茶，你们喝什么？'),
        ('给我留一杯，不加糖。','等会儿，我这边还没打完呢。','来杯热的，刚才紧张得手凉。','浓一点，下一场还得靠它。')),
    'yard': (
        ('回去怎么跟船厂解释啊。','这回船厂又要加班了。','上次的修理费还没付完呢。','今天这笔账又得记在船厂了。'),
        ('就说是海鸥撞的。','顺便帮我问问能不能打折。','跟他们说，老客户又来了。','先别结账，等我们回来一起算。')),
    'seats': (
        ('观众席第一排，视野不错。','我把镜头切过来了，你们继续。','我先坐板凳了，接下来就看你们的。','我这边安静了，终于能看你们打了。'),
        ('坐稳了，精彩的还在后头。','看可以，别给我报倒计时啊。','记得挑个好看的角度。','那你帮我记着这轮打了几发。')),
    'next': (
        ('下一把我想换艘船。','下一场我还是带条腿快的吧。','下次出门前得好好挑挑船。'),
        ('试试开我的？','换船之前先换个出门方向。','不用换，下次咱俩走一边。','那我下局还给你留个位置。')),
    'camera': (
        ('刚才有谁截图了？','刚才那一幕，有人录下来吗？','有回放吗？我得再看一遍。'),
        ('光顾着看了，忘按了。','你确定想再看一遍？','我这边镜头全是水柱。','等回港一起复盘。')),
    'watch': (
        ('还没结束，剩下的看你们了。','我先下班，你们加油。','我就打到这了，接力吧。','我在这儿等你们的好消息。'),
        ('收到，交给我们。','别急着走，结局还没定呢。','还在打，等我们的消息。','这边还顶得住。')),
    'torpedo': (
        ('雷缝看着挺宽，船过不去。','刚躲完第一条，后面还有一条。','刚才那条雷是真没躲开。','我这船偏偏就比雷缝宽一点。'),
        ('我看着都替你打舵了。','下次提前半个船身试试。','我也老是盯着第一条看。','看着能过，真不好说。')),
    'fire': (
        ('火灭了，船也没了。','船上的火比我坚持得久。','这把烧得也太旺了。','早知道留一手损管了。'),
        ('回港我送你俩灭火器。','这火看得我都想按损管了。','下次一起带防火旗吧。')),
    'flood': (
        ('进水太快，水泵都快冒烟了。','船舱里已经可以养鱼了。','堵完这头，那头又进水了。'),
        ('我看船厂得给你换个大泵。','这回真得上坞了。','别忘了把鱼带回去。')),
    'ram': (
        ('这次靠得有点太近了。','两条船，愣是没给对方留条路。','没想到会用船头收场。'),
        ('下次记得留条航道。','这下认识得够直接了。','真是贴脸打啊。')),
    'bomb': (
        ('下次我跟紧防空船。','头顶这波炸弹是真准。','光顾看海面，忘记天上了。'),
        ('天上也得留一只眼啊。','下回咱们把防空圈叠起来。','那波飞机确实难缠。')),
    'guns': (
        ('这轮齐射有点疼。','这几发落点也太准了。','刚才那轮我是真没扭开。','下一场不能再这么接炮弹了。'),
        ('我隔着屏幕都想打舵。','下回咱俩错开点接火力。','这个角度确实难躲。','换我也够呛。')),
}
GENERAL = ('tea','yard','seats','next','camera','watch')
CAUSE = dict(ship='torpedo',airTorpedo='torpedo',torpedo='torpedo',bomb='bomb',
             ram='ram',fire='fire',flood='flood',mainAP='guns',mainHE='guns',
             secondaryHE='guns',secondaryAP='guns')

ROLE_REPLIES = {
    'escort': ('我会留意队友的侧翼。','护航的事交给我。'),
    'sniper': ('我找机会补一轮。','我在后面盯着呢。'),
    'scout': ('我会多看着点前面。','我去留意一下海面。'),
    'torpedo': ('等我找个好角度送一排雷。','我再找找放雷的机会。'),
    'rush': ('我会给自己留条退路的。','好，我这回悠着点。'),
    'hunter': ('我会盯着对面的驱逐舰。','我先留意小船。'),
    'kite': ('我会留好转身的距离。','我拉开点打。'),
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
    'hello': ('在呢，舰长。','收到，听得很清楚。','在的，今天一起打。','嗨，祝你这局手感好。'),
    'thanks': ('不客气。','应该的，咱们一队嘛。','小事，下次还一起。','互相照应。'),
    'sorry': ('没事，继续打。','别放在心上。','没关系，咱们还有机会。','谁都有手滑的时候。'),
    'luck': ('也祝你好运！','加油，稳着来。','祝大家旗开得胜。','一起努力！'),
    'praise': ('哈哈，手感来了。','这局大家配合得好。','彼此彼此。','多谢夸奖！'),
    'laugh': ('哈哈哈。','我也没忍住。','你这么一说我也乐了。'),
    'gg': ('打得过瘾！','有机会再来一局。','辛苦了，舰长。','好久没这么热闹了。'),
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
    'cancel':'收到，解除集火，自由开火。',
    'idle':'现在没有在执行集火指令。',
    'smoke':'烟幕已开启，注意别冲出烟区。',
    'screened':'你已经在烟幕里了。',
    'no_smoke':'附近没有能给你拉烟的队友。',
    'no_contact':'还没发现符合指令的目标。',
    'no_threat':'你周围 12 公里内还没发现敌舰。',
    'unavailable':'看见目标了，暂时没人能提供炮火支援。',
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
        return '正在集火%s，距你约 %.1f 公里。' % (label,km)
    return '收到，优先打距你约 %.1f 公里的%s。' % (km,label)


def topic(text):
    text=text.strip().lower()
    if not text or text.startswith(('/', '!', 'cheat_')):
        return None
    for kind,phrases in KEYWORDS:
        if any(p in text for p in phrases):
            return kind
    return next((WORDS[w] for w in re.findall('[a-z0-9_]+',text) if w in WORDS),None)
