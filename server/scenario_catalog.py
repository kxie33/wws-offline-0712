# coding: utf-8
"""Offline layouts. Positions are (x,z) in 1219756 space, times are battle seconds."""
from collections import namedtuple

Wave = namedtuple('Wave','at origin role ships')


def point(x,z):
    return float(x),0.,float(z)


def wave(at,x,z,role,ships):
    return Wave(at,point(x,z),role,ships.split())


class Scenario(object):
    def __init__(self,mode,name,kind,minutes,brief,key,start,route,waves,stations=()):
        self.mode,self.KEY,self.DURATION=mode,key,minutes*60
        self.brief=(mode,name,kind,minutes,brief)
        self.start=point(*start)
        self.route=[point(*p) for p in route]
        self.waves=waves
        # Permanent stations enter with the initial scene. Only mobile groups
        # participate in the wave clock and reinforcement warnings.
        self.formations=list(waves)+list(stations)
        self.groups=[i for i,w in enumerate(self.formations) for _ in w.ships]
        self.ENEMIES=len(self.groups)

    def terrain(self):
        from arena_terrain import for_map
        if self.KEY in NATIVE_SPACES:
            from operations import operation_terrain
            return operation_terrain(self.KEY)
        return for_map('spaces/'+self.KEY)

    def roster(self,tier,draw=None):
        from operation_scenarios import roster
        return roster(self,tier,draw)

    def deploy(self,spec,sea,extras,lanes=None):
        from operation_scenarios import deploy
        return deploy(self,spec,sea,extras)


NATIVE_SPACES=('s07_Advance','s09_LePVE','s10_USS_CL')
SCENARIOS=(
    Scenario('aegis',u'神盾',u'夺回船团',20,
             u'向北突破日舰屏障，全歼前两批护航舰。接管运输船后，掩护至少一艘驶入东北撤离区。',
             '37_Ridge',(-390,-460),[(-165,215),(550,490)],[
        wave(0,-290,-60,'screen','JD004 JC013 JC005 JC007'),
        wave(135,-225,340,'guard','JC013 JC005 JC005 JC007 JB003'),
        wave(335,-530,510,'pursue','JC008 JB007 JD105'),
        wave(510,395,650,'intercept','JD106 JC007 JC008 JB006'),
        wave(690,670,80,'pursue','JB010 JC009 JD107')]),
    Scenario('narai',u'那莱',u'登陆作战',20,
             u'护送登陆船队突破西侧封锁，进入东南港湾。至少保住一艘运输船，清除港内守军及反攻舰队。',
             's07_Advance',(-385,375),[(-220,0),(194,-141)],[
        wave(0,-295,120,'screen','AD019 AC024 AC005'),
        wave(140,-90,-225,'guard','AD014 AC005 AB006 AC106'),
        wave(310,315,55,'intercept','AC004 AD005 AB034 AC107'),
        wave(490,410,-315,'pursue','AD006 AC106 AC005 AB008'),
        wave(665,-80,-425,'pursue','AC107 AB034 AD005')]),
    Scenario('hermes',u'赫尔墨斯',u'旗舰护航',25,
             u'护送载金旗舰鲁昂前往西北。旗舰将在中途停航抢修 50 秒，警戒两翼，拦截最后的驱逐舰突击。',
             's09_LePVE',(500,-495),[(20,-40),(-380,425)],[
        wave(0,435,75,'screen','GD104 GC104 GC105'),
        wave(155,-320,-485,'pursue','GD105 GC106 GB105'),
        wave(350,90,490,'intercept','GC107 GB106 GB107 GD106'),
        wave(520,-585,90,'pursue','GD107 GC106 GC108'),
        wave(695,-515,575,'intercept','GD106 GD107 GD108 GC107')]),
    Scenario('cherry',u'绽放',u'滩头反击',20,
             u'守住滩头，击退两波夜袭后与友军巡洋舰会合。北上摧毁西、东两处固定航母群，包括航母与护航舰。标记圈只指示目标，无需占领。',
             's10_USS_CL',(20,-575),[(-45,-300),(-300,245),(325,395)],[
        wave(0,-435,-215,'raid','JD004 JD105 JC005 JC007'),
        wave(140,440,-70,'raid','JD106 JC005 JC007 JC008'),
        wave(570,25,685,'pursue','JD106 JD108 JC007')],stations=[
        wave(0,-300,245,'anchorage','JA006 JC005 JC007'),
        wave(0,325,395,'anchorage','JA009 JC007 JC008')]),
    Scenario('arctic',u'北极船团',u'极地救援',25,
             u'在西侧两处会合区接应失散货轮。每处至少一艘友方作战舰靠近即可引航。完成两处搜索，护送至少一艘货轮抵达东侧。',
             '35_NE_north_winter',(-530,-485),[(-445,-135),(-285,365),(550,295)],[
        wave(0,-140,-365,'screen','GD104 GC104 GC105'),
        wave(165,-630,435,'intercept','GD105 GC105 GB105'),
        wave(355,45,640,'pursue','GD106 GC106 GC107 GB106'),
        wave(530,590,-210,'intercept','GC107 GB107 GD106'),
        wave(735,240,630,'pursue','GD107 GC108 GD105 GB106')]),
    Scenario('tokyo',u'午夜运输',u'截断补给',20,
             u'拦截三批开往南方卸货区的日军运输驱逐舰。放过三艘即告失败。阻断运输后，击沉掩护撤退的战列舰。',
             '01_solomon_islands',(-295,-250),[(165,-305),(295,225)],[
        wave(0,-280,390,'runner','JD003 JD004 JC013'),
        wave(165,80,410,'runner','JD004 JD105 JC005 JC007'),
        wave(345,390,325,'runner','JD105 JD106 JC005 JC008'),
        wave(555,280,380,'capital','JB010 JD106 JC007 JC009')]),
    Scenario('pacific',u'大洋攻势',u'逐岛推进',25,
             u'保护圣迭戈。依次扫清三处据点的警戒舰并在圈内驻留 30 秒，警惕敌方增援。当前用警戒舰代替岸炮。',
             '40_Okinawa',(-475,-490),[(-330,-90),(160,40),(365,420)],[
        wave(0,-470,10,'guard','JD004 JC013 JC005'),
        wave(160,-550,435,'intercept','JC005 JD105 JB007'),
        wave(320,240,-40,'guard','JC007 JB006 JD106 JC005'),
        wave(520,560,-285,'pursue','JC008 JD107 JC007'),
        wave(715,450,515,'guard','JB010 JC008 JC009 JD106')]),
    Scenario('trial',u'烈火试炼',u'近海演习',15,
             u'I–II 级击退入侵舰队，III–IV 级击沉战列舰后控制其沉没海域，V 级以上拦截运输驱逐舰并击沉航母。',
             '10_NE_big_race',(-305,-305),[(65,105),(251,312)],[
        wave(0,-165,260,'screen','JD002 JC035 JC015'),
        wave(135,295,5,'raid','JD024 JC015 JC013'),
        wave(285,120,195,'capital','JB003 JC013 JD004'),
        wave(465,330,390,'carrier','AA004 JD004 JD105')]),
    Scenario('swarm',u'钢铁蜂群',u'搜索歼灭',18,
             u'歼灭中央海域受损的战列舰，再依次夺取西北和东北两处要地。留意从侧翼赶来的反击舰队。',
             '18_NE_ice_islands',(30,-450),[(7,30),(-305,335),(345,315)],[
        wave(0,0,30,'capital','GB105 GD103 GC103'),
        wave(145,405,-95,'raid','GD104 GC104 GC103'),
        wave(315,-425,470,'guard','GC104 GD104 GB104'),
        wave(515,505,370,'guard','GD105 GC105 GC104 GB104')]),
    Scenario('hive',u'蜂巢',u'双区护卫',20,
             u'护送旗舰与航母分别进入西、东两个防区，保护两舰并守住阵地，击退最后一波反攻。任一要舰沉没或防区失守即失败。',
             '13_OC_new_dawn',(-30,-405),[(-250,60),(260,85)],[
        wave(0,-235,330,'raid','JD003 JC035 JC015'),
        wave(145,345,315,'raid','JD003 JD004 JC013'),
        wave(305,-495,135,'pursue','JC005 JD004 JC013'),
        wave(500,455,105,'pursue','JD105 JC005 JB003'),
        wave(685,0,485,'raid','JD004 JD105 JB007 JC013')]),
)
