# coding: utf-8
"""Exercise rendered forms and art through the real loopback HTTP service."""
import httplib
import os
import re
import sqlite3
import sys
import tempfile
import unittest
import urllib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import port_arsenal
import port_store
import port_tiny
import port_web
from port_tech_tree import EXTRA_RTS


PAGES = ('armory', 'shop', 'inventory', 'profile', 'guide', 'settings')
ISHIZUCHI, FLINT = 4286527184, 3553540080
CAMOUFLAGE, ZULU = 4293849008, 4293750704


class PortWebTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix='wws0712-port-web-')
        self.addCleanup(os.rmdir, folder)
        self.path = os.path.join(folder, 'test.sqlite3')
        self.prefs = os.path.join(folder, 'nonexistent-preferences.xml')
        self.addCleanup(self.remove_database)
        self.initial = port_store.load_profile(self.path, self.prefs, qa=True)
        self.events = []
        self.server = port_web.start(self.events.append, port=0, database=self.path)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        self.assertEqual(self.server.database, self.path)

    def test_f8_mode_page(self):
        old=port_web.MODE_FILE
        self.addCleanup(setattr,port_web,'MODE_FILE',old)
        port_web.MODE_FILE=self.path+'.mode'
        self.addCleanup(lambda: os.path.exists(self.path+'.mode') and os.remove(self.path+'.mode'))
        page=self.page('asymmetric')
        self.assertIn(u'0.5% 耐久',page)
        self.assertIn('href="/operations"',page)
        self.assertIn('href="/tasks"',page)
        self.assertIn('href="/rewards"',page)
        lobby=self.page('operations')
        self.assertIn('href="/tasks"',lobby)
        self.assertIn('href="/tasks"',self.page('results'))
        self.assertIn(u'本月挑战',self.page('tasks'))
        for i in range(1,6):
            self.assertIn(u'最终任务',self.page('tasks?chapter='+str(i)))
        self.assertFalse(self.events)
        self.assertEqual(lobby.count('href="/newport?band='),4)
        for band in ('coast','line','veteran','summit'):
            path='newport?band='+band
            self.assertIn(path,lobby)
            brief=self.page(path)
            self.assertEqual(brief.count('type="radio"'),9 if band=='coast' else 15)
            self.assertEqual(brief.count(' checked'),1)
            if band!='veteran':
                selection=band+'_narai'
                self.assertIn(u'失效',self.page('newport',form=self.form(path),choice='narai',intent='save'))
                self.assertIn(u'已保存',self.page('newport',form=self.form(path),choice=selection,intent='save'))
                self.assertIn('value="'+selection+'" checked',self.page(path))
                self.assertIn(port_web.operation_center.label(selection),self.page('operations'))
        page=self.page('newport')
        self.assertIn(u'接应罗密欧',page)
        self.assertNotIn(u'敌舰数量',page)
        self.assertIn(u'0.5%',page)
        self.assertEqual(page.count('type="radio"'),15)
        self.assertIn(u'进入行动',page)
        self.assertIn(u'仅选择',page)
        self.assertEqual(page.count(' checked'),1)
        import operation_center
        for mode in operation_center.KEYS+('random',):
            if mode!='random':
                page=self.page('newport')
                self.assertIn('value="'+mode+'"',page)
            token=re.search('name="form" value="([^"]+)"',page).group(1)
            if mode=='random':
                token=re.search('name="form" value="([^"]+)"',self.page('asymmetric')).group(1)
                page=self.page('asymmetric',form=token,choice=mode)
            else:
                page=self.page('newport',form=token,choice=mode,intent='save')
            self.assertIn(u'已保存',page)
            self.assertEqual(port_web.selected_mode(),mode)

    def test_reward_controls_persist_pause_lock_and_stop_stale_writes(self):
        import battle_economy as eco
        def change(action, revision, **params):
            return self.page('rewards', form=self.form('rewards'), revision=revision, action=action, **params)
        self.assertIn(u'额外收益已暂停', self.page('rewards'))
        self.assertNotIn('battleEconomy', self.state())
        self.assertIn(u'参数已锁定', change('lock', 0, tab='income', credits='2.25', xp=8, freeXP=15, crewXP=11))
        self.assertEqual(eco.profile(self.state())['values']['credits'], 225)
        self.assertIn(u'请先解锁', change('classic', 1))
        self.assertIn(u'额外收益已启用', change('enable', 1))
        self.assertIn(u'其他页面更新', change('unlock', 1))
        self.assertIn(u'额外收益已暂停', change('pause', 2))
        self.assertTrue(eco.profile(self.state())['locked'])
        self.assertEqual(eco.profile(self.state())['values']['credits'], 225)
        change('unlock', 3)
        change('classic', 4)
        self.assertEqual(eco.profile(self.state())['values'], eco.defaults(True))
        change('recommended', 5)
        self.assertEqual(eco.profile(self.state())['values'], eco.defaults())
        for rev, tab, field in ((6, 'resources', 'steel_step'), (7, 'operations', 'summit_rate')):
            page = 'rewards?tab='+tab
            params = dict(re.findall(r'<input [^>]*name="([^"]+)" value="([^"]*)"', self.page(page)))
            self.assertEqual(params['revision'], str(rev))
            self.assertIn(field, params)
            params[field] = '175'
            self.assertIn(u'已保存本页', self.page(page, action='save', **params))
            self.assertEqual(eco.profile(self.state())['values'][field], 175)
        self.assertFalse(self.events)

    def test_repeatable_signal_purchase_and_single_use_form(self):
        page='rewards?tab=flags'
        self.assertIn(u'全局经验 +777%', self.page(page))
        key=4270682032
        initial=self.state()
        for n in (1,2):
            token=self.form(page)
            params=dict(action='buy', form=token, signal=key, count=2)
            self.assertIn(u'已购入', self.page(page, **params))
            self.assertIn(u'已过期', self.page(page, **params))
            state=self.state()
            self.assertEqual(state['wallet']['credits'],initial['wallet']['credits']-n*250000)
            self.assertEqual(state['storage'][key],initial['storage'].get(key,0)+2*n)
            self.assertEqual(self.last_delta()['moneyCR'],-250000)
        self.assertNotIn('battleEconomy', state)

    def test_operation_announcer(self):
        import client_locale, operation_voice as voice
        for module,name,path in [(voice,'SETTING',self.path+'.voice'),
                                 (client_locale,'PREFERENCES',self.prefs)]:
            self.addCleanup(setattr,module,name,getattr(module,name))
            setattr(module,name,path)
            self.addCleanup(lambda p=path: os.path.exists(p) and os.remove(p))
        self.addCleanup(setattr,voice,'available',voice.available)
        voice.available=lambda: list(voice.LANGUAGES)
        current=port_web.selected_mode()
        def prefs(lang,mod):
            with open(self.prefs,'wb') as f:
                f.write('<root><ui><locale>%s</locale></ui><sound><voice_mod>%s</voice_mod></sound></root>'%(lang,mod))
        def token():
            return re.findall('name="form" value="([^"]+)"',self.page('asymmetric'))[-1]
        prefs('zh-CN','IDS_SOUND_MOD_NATION_PLUS')
        self.assertEqual(voice.effective(voice.selected()),'zh_cn')
        self.assertIn(u'跟随客户端（简体中文）',self.page('asymmetric'))
        prefs('zh-CN','en-US')
        self.assertEqual(voice.effective('auto'),'en')
        saved=token()
        page=self.page('asymmetric',form=saved,announcer='ja')
        self.assertIn('value="ja" selected',page)
        self.assertEqual(voice.selected(),'ja')
        self.page('asymmetric',form=saved,announcer='off')
        self.page('asymmetric',form=token(),announcer='../en')
        self.assertEqual(voice.selected(),'ja')
        self.assertIsNone(voice.clip('../whale_start'))
        self.page('asymmetric',form=token(),announcer='off')
        self.assertIsNone(voice.clip('whale_start'))
        self.page('asymmetric',form=token(),announcer='auto')
        prefs('tr','IDS_SOUND_MOD_NATION_PLUS')
        self.assertEqual(voice.effective(voice.selected()),'off')
        self.assertEqual(current,port_web.selected_mode())

    def test_equipment(self):
        page=self.page('arp-equipment')
        self.assertEqual(page.count('<article>'),12)
        self.assertIn('28.35',page)
        self.assertIn('16.20',page)
        self.assertIn('1080 m/s',page)
        self.assertEqual(page.count(u'HE ×2'),2)
        self.assertEqual(page.count(u'HE ×3'),10)
        self.assertEqual(page.count(u'AP ×3'),1)
        for speed in (930,970):
            self.assertIn(u'HE ×3</td><td>12.00 秒</td><td>%d m/s'%speed,page)

    def test_operation_launch(self):
        import operation_center, port_arena
        old = port_web.MODE_FILE
        self.addCleanup(setattr,port_web,'MODE_FILE',old)
        port_web.MODE_FILE=self.path+'.mode'
        self.addCleanup(lambda: os.path.exists(self.path+'.mode') and os.remove(self.path+'.mode'))
        def receive(job):
            db = sqlite3.connect(self.path)
            try:
                arena = port_arena.Arena(db)
                result = job.submit(arena)
                self.events.append((arena.phase,arena.battle_mode,bool(result['sequence'])))
            finally:
                db.close()
        self.server.notify=receive
        for mode,(band,action) in operation_center.CHOICES.items():
            self.assertEqual(self.request('/art/operation-'+action+'.png')[0],'image/png')
            url = operation_center.port_art.operation_url(action)
            path='newport?band='+band.key
            self.assertIn(url,self.page(path))
            self.assertEqual(self.request(url)[0],'image/jpeg' if url.endswith('.jpg') else 'image/png')
            key = self.form(path)
            self.assertIn(u'已加入排队',self.page('newport',form=key,choice=mode,intent='launch'))
            self.assertEqual(self.events[-1],('queued',mode,True))
            self.assertIn(u'失效',self.page('newport',form=key,choice=mode,intent='launch'))
        self.assertEqual(len(self.events),54)

    def remove_database(self):
        if os.path.isfile(self.path):
            os.remove(self.path)

    def state(self):
        db = sqlite3.connect(self.path)
        try:
            return port_store.read(db)
        finally:
            db.close()

    def request(self, path, params=None):
        conn = httplib.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        try:
            if params is None:
                conn.request('GET', path)
            else:
                form = urllib.urlencode({k: v.encode('utf-8') if isinstance(v, unicode) else v
                                         for k, v in params.items()})
                base = 'http://127.0.0.1:%d' % self.server.server_port
                conn.request('POST', path, form, {
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'Origin': base, 'Referer': base + path})
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, 200, path)
            self.assertEqual(len(data), int(response.getheader('Content-Length')), path)
            return response.getheader('Content-Type').split(';')[0], data
        finally:
            conn.close()

    def page(self, page, **params):
        mime, body = self.request('/' + page, params or None)
        self.assertEqual(mime, 'text/html')
        return body.decode('utf-8')

    def form(self, page):
        match = re.search(r'name="form" value="([^"]+)"', self.page(page))
        self.assertIsNotNone(match, page)
        return match.group(1)

    def tile(self, html, item):
        match = re.search(r'<article [^>]*data-id="%d"[^>]*>.*?</article>' % item, html, re.S)
        self.assertIsNotNone(match, item)
        return match.group(0)

    def last_delta(self):
        calls = self.events[-1]
        self.assertEqual(calls[0]['name'], 'receiveChanges')
        raw = calls[0]['data'].decode('hex')
        size = ord(raw[0])
        self.assertEqual(size, len(raw) - 1)
        return port_tiny.loads(raw[1:])

    def test_pages_and_all_referenced_images(self):
        images = set()
        for page in PAGES + ('roster',):
            html = self.page(page)
            self.assertIn(u'<title>%s</title>' % port_web.PAGES[page], html)
            # The native clan panel has its own navigation strip.
            for dest in (('roster',) if page == 'roster' else PAGES):
                self.assertIn('href="/%s"' % dest, html)
            images.update(re.findall(r'src="(/art/[^"]+)"', html))
            if page == 'shop':
                import port_ships
                self.assertEqual(html.count('data-group="premium"'),
                                 478 if port_ships.NATIVE_RESEARCH else sum(port_ships.shop_eligible(s) for s in port_ships.SHIPS.values())-len(port_ships.REFITS))
                self.assertNotIn('3247355696', html)
                self.assertIn('data-price="7500"', self.tile(html, ISHIZUCHI))
            if page == 'armory':
                self.assertEqual(len(re.findall(r'<article [^>]*data-group="bundle"', html)), len(port_arsenal.offers(self.initial)))
                self.assertIn(u'弗林特', self.tile(html, 201))
                self.assertIn(u'常规补给', html)
            if page == 'inventory':
                self.assertIn(u'出售', self.tile(html, CAMOUFLAGE))
        mime, css = self.request('/port.css')
        self.assertEqual(mime, 'text/css')
        images.update(re.findall(r'url\([\'"]?(/art/[^\'")]+)', css))
        mime, js = self.request('/port.js')
        self.assertEqual(mime, 'application/javascript')
        self.assertIn('hideDetail', js)
        self.assertGreater(len(images), 200)
        for path in sorted(images):
            mime, data = self.request(str(path))
            if path.endswith('.png'):
                self.assertEqual(mime, 'image/png', path)
                self.assertTrue(data.startswith('\x89PNG\r\n\x1a\n'), path)
            else:
                self.assertEqual(mime, 'image/jpeg', path)
                self.assertTrue(data.startswith('\xff\xd8'), path)
        self.assertEqual(self.events, [])

    def test_modern_technology_tree_shows_research_edges_and_compatibility(self):
        from port_tech_tree import GOLD_TARGETS, SHIPS_1511, TECH_TARGETS
        self.assertIn('href="/tech-tree"', self.page('guide'))
        html = self.page('tech-tree')
        from port_tech_tree import ROUTES, PAN_CRUISERS, SHOP_LINES
        if 'europe' in SHOP_LINES:
            extended = any(r.get('region')=='Pan_America' for r in ROUTES.values())
            self.assertEqual((len(TECH_TARGETS),len(GOLD_TARGETS)),(277,511) if extended else (268,522))
        else:
            self.assertEqual(len(TECH_TARGETS), (230 if PAN_CRUISERS else 222) if ROUTES else 129)
            self.assertEqual(len(GOLD_TARGETS), 542 if ROUTES else 621 if EXTRA_RTS else 370)
        ids = re.findall(r'<tr id="((?:gold-)?[A-Z0-9]+)">', html)
        self.assertEqual(len(ids), len(TECH_TARGETS)+len(GOLD_TARGETS))
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(html.count('<tr id="rts-'),len(EXTRA_RTS))
        for sid in EXTRA_RTS:
            self.assertIn('id="rts-%d"'%sid,html)
        for code in ('PGSD111', 'PASB012', 'PASC507'):
            self.assertNotIn('id="%s"' % code, html)
        for code, label in [('PJSB111', u'XI 萨摩'), ('PASA110', u'有旧 RTS 航母'),
                            ('PWSC019', u'15.11 抢先体验'), ('PASA518', u'0.7.12 RTS'),
                            ('PGSA518', u'0.7.12 RTS'), ('PASA598', u'0.7.12 RTS'),
                            ('PASB820', u'0.7.12 原始舰体与涂装'),
                            ('PASA920', u'扩展航母' if EXTRA_RTS else u'有同路径旧版舰体，待适配配装或等级'),
                            ('PGSB002', u'0.7.12 高级商店')]:
            row = re.search(r'<tr id="%s">(.*?)</tr>' % code, html).group(1)
            self.assertIn(label, row)
        row = re.search(r'<tr id="PJSB111">(.*?)</tr>', html).group(1)
        self.assertIn('href="#PJSB018"', row)
        self.assertIn(u'已接入', row)
        self.assertIn(u'萨摩', row)
        self.assertIn(u'320,000 经验' if ROUTES else u'离线研发', row)
        self.assertIn('id="PJSD111"', html)
        self.assertIn('href="/tech-tree#superships"', self.page('settings'))

        satsuma = SHIPS_1511['PJSB111']
        self.assertTrue(satsuma['models']['PJUH933_SATSUMA'][0]['path'].endswith('JSB052_Satsuma_1945.model'))
        self.assertFalse(satsuma['models']['PJUH933_SATSUMA'][0]['sharedPath'])
        self.assertIn('PCEP121_Permo_11_lvl', satsuma['finishes'])

    def test_regional_shop_lines_and_free_roots(self):
        from port_tech_tree import SHOP_LINES, TECH_TARGETS
        if 'europe' not in SHOP_LINES:
            self.skipTest('Regional branches are not installed')
        shop=self.page('shop')
        for key,root,count,terminal in [('europe','PWSC101',24,'PWSD111'),
                                        ('netherlands','PHSC101',13,'PHSC010'),
                                        ('spain','PSSC101',10,'PSSC110')]:
            page='tech-tree?line='+key
            self.assertIn('/'+page,shop)
            html=self.page(page)
            self.assertEqual(html.count('<article '),count)
            self.assertIn('id="%s"'%terminal,html)
            self.assertIn(u'无法完成',self.page(page,form=self.form(page),ship=terminal,
                                                operation='research',parent=root))
            self.assertIn(u'已研发',self.page(page,form=self.form(page),ship=root,operation='research'))
            self.assertIn(u'已入港',self.page(page,form=self.form(page),ship=root,operation='buy'))
            self.assertTrue(dict(self.state()['ships'])[TECH_TARGETS[root]['id']][0])
        self.assertEqual(self.state()['wallet'],self.initial['wallet'])

    def test_regional_pages_preserve_original_crew_pools(self):
        import port_ships,port_crew
        from port_tech_tree import SHOP_LINES
        routes=port_ships.NATIVE_RESEARCH
        if not any(r.get('nation')=='Europe' for r in routes.values()):
            self.skipTest('Independent European page not installed')
        html=self.page('shop')
        for region,title,count in [('Europe',u'欧洲',24),('Netherlands',u'荷兰',13)]:
            self.assertIn(u'<option value="%s">%s</option>'%(region,title),html)
            self.assertIn('/art/n%s.png'%region,html)
            self.assertEqual(SHOP_LINES[region.lower()][1],title)
            group=[sid for sid,r in routes.items() if r.get('region')==region]
            self.assertEqual(len(group),count)
            for sid in group:
                self.assertEqual(port_ships.SHIPS[sid]['nation'],region)
                pool='Poland' if routes[sid]['code'].startswith('PWSD') else 'Germany'
                self.assertEqual(port_crew.crew_nation(sid),pool)

    def test_spanish_nation_filter_and_compatibility(self):
        import port_crew,port_items,port_ships
        from port_tech_tree import TECH_TARGETS, SHOP_LINES
        if not any(row.get('nation')=='Spain' for row in port_ships.NATIVE_RESEARCH.values()):
            self.skipTest('Spain trial not installed')
        html=self.page('shop')
        self.assertIn(u'<option value="Spain">西班牙</option>',html)
        self.assertIn('/art/nSpain.png',html)
        self.assertEqual(SHOP_LINES['spain'][1],u'西班牙')
        self.assertEqual(sum(s['nation']=='Spain' for s in port_ships.SHIPS.values()),10)
        for tier in range(1,11):
            sid=TECH_TARGETS['PSSC%d'%(100+tier)]['id']
            ship=port_ships.SHIPS[sid]
            self.assertEqual(ship['nation'],'Spain')
            self.assertEqual(port_crew.crew_nation(sid),'Italy')
            legacy=dict(ship,nation='Italy')
            del legacy['legacyNation']
            for mid,item in port_items.ITEMS.items():
                if item['kind']=='Modernization':
                    slot=item['slot']
                    self.assertEqual(port_items.modernization_allowed(ship,slot,mid),
                                     port_items.modernization_allowed(legacy,slot,mid))
        self.assertEqual(port_ships.SHIPS[4179539696]['nation'],'Italy')

    def test_pan_cruiser_route_shared_by_shop_and_native_port(self):
        import port_ships, port_arena
        from port_tech_tree import PAN_CRUISERS, TECH_TARGETS
        page='tech-tree?line=pan-america'
        if not PAN_CRUISERS:
            self.assertNotIn('/'+page,self.page('shop'))
            self.skipTest('Pan-American trial is not installed')
        self.assertIn('/'+page,self.page('shop'))
        self.assertEqual(len(PAN_CRUISERS),10)
        html=self.page(page)
        total=21 if 'id="PVSB010"' in html else 10
        self.assertEqual(html.count('<article '),total)
        self.assertIn(u'免费研发',html)
        self.assertIn(u'先研发 IX 级',html)
        self.assertIn(u'无法完成',self.page(page,form=self.form(page),ship='PVSC110',
                                        operation='research',parent='PVSC109'))
        self.assertEqual(self.state()['wallet'],self.initial['wallet'])
        state=self.state()
        state['wallet'].update(credits=100000000,freeXP=1000000)
        db=sqlite3.connect(self.path)
        try:
            with db:
                port_store.save(db,state)
        finally:
            db.close()
        xp,credits=1000000,100000000
        for i,code in enumerate(PAN_CRUISERS):
            row=TECH_TARGETS[code]
            sid=row['id']
            opts=dict(parent=PAN_CRUISERS[i-1]) if i else {}
            token=self.form(page)
            result=self.page(page,form=token,ship=code,operation='research',**opts)
            self.assertIn(u'已研发',result)
            self.assertIn(u'已过期',self.page(page,form=token,ship=code,operation='research',**opts))
            self.assertIn(u'已入港',self.page(page,form=self.form(page),ship=code,operation='buy'))
            xp-=row['xp']
            credits-=row['credits']
            saved=self.state()
            self.assertTrue(dict(saved['ships'])[sid][0])
            self.assertEqual(saved['wallet']['freeXP'],xp)
            self.assertEqual(saved['wallet']['credits'],credits)
            self.assertEqual(saved['slots'],state['slots']-i-1)
            self.assertTrue(port_arena.native_ship(saved,sid)['guns'])
            self.assertEqual(port_ships.SHIPS[sid]['costGold'],0)
            for key,unit in port_ships.NATIVE_RESEARCH[sid].get('upgrades',{}).items():
                if unit['type']=='_Hull' and i+1<len(PAN_CRUISERS):
                    child=PAN_CRUISERS[i+1]
                    if port_ships.NATIVE_RESEARCH[TECH_TARGETS[child]['id']]['module']==int(key):
                        self.assertIn(u'无法完成',self.page(page,form=self.form(page),ship=child,
                                                       operation='research',parent=code))
                self.assertIn('name="module" value="%s"'%key,self.page(page))
                for op,msg in [('module-research',u'配件已研发'),('module-fit',u'配件已安装')]:
                    self.assertIn(msg,self.page(page,form=self.form(page),ship=code,module=key,operation=op))
                xp-=unit['costXP']
                credits-=unit['costCR']
                saved=self.state()
                self.assertEqual(saved['wallet']['freeXP'],xp)
                self.assertEqual(saved['wallet']['credits'],credits)
        self.assertIn(u'无法完成',self.page('shop',form=self.form('shop'),item=sid,operation='buy'))
        self.assertEqual(self.state()['wallet'],saved['wallet'])
        self.assertIn('10 / %d'%total,self.page(page))

    def test_pan_gold_bundle_and_native_research_share_one_hull(self):
        import port_ships as ps
        from port_tech_tree import PAN_CRUISERS, TECH_TARGETS
        if not PAN_CRUISERS:
            self.skipTest('Pan-American trial is not installed')
        sid=TECH_TARGETS['PVSC102']['id']
        follow=TECH_TARGETS['PVSC103']['id']
        self.assertEqual(ps.shop_price(ps.SHIPS[sid]),1500)
        self.page('shop',form=self.form('shop'),item=sid,operation='buy')
        state=self.state()
        self.assertEqual(state['wallet']['gold'],self.initial['wallet']['gold']-1500)
        self.assertTrue(dict(state['ships'])[sid][0])
        self.assertIn(u'已入港',self.page('tech-tree?line=pan-america'))
        ps.apply(state,'ExploreShip',dict(shipID=follow,prevShipID=sid))
        self.assertIn(follow,dict(state['ships']))
        self.assertRaises(ValueError,ps.buy_special,state,sid)
        ps.apply(state,'SellShip',dict(shipID=sid))
        self.assertFalse(dict(state['ships'])[sid][0])
        ps.apply(state,'BuyShip',dict(shipID=sid))
        self.assertTrue(dict(state['ships'])[sid][0])

    def test_reference_and_dock_can_share_a_short_code(self):
        from port_tech_tree import display_name
        from port_ships import SHIPS
        for code,other in [('PASA510','Roosevelt'),('PISC110','Venezia'),('PGSC010','Prinz_Adalbert')]:
            ship=next((s for s in SHIPS.values() if s['index']==code),None)
            if not ship or ship['name']==code+'_'+other:
                continue
            name=display_name({'name':code+'_'+other,'title':'untranslated'})
            self.assertNotEqual(name,'untranslated')
            self.assertNotEqual(name,port_web.title(ship))

    def test_offline_settings_edit_balances_research_and_ship_dispersion(self):
        from port_ships import SHIPS
        html = self.page('settings', form=self.form('settings'), operation='currency',
                         currency='gold', amount='12345')
        self.assertIn(u'余额已保存', html)
        self.assertEqual(self.state()['wallet']['gold'], 12345)
        self.assertEqual(self.last_delta()['moneyGL'], 12345-self.initial['wallet']['gold'])
        before = self.state()
        yamato = next(sid for sid,ship in SHIPS.items() if ship['index']=='PJSB018')
        html = self.page('settings', form=self.form('settings'), operation='research', ship=yamato)
        self.assertIn(u'已研发所选战舰', html)
        after = self.state()
        self.assertFalse(dict(after['ships'])[yamato][0])
        self.assertGreater(len(after['ships']), len(before['ships'])+1)
        self.assertEqual((after['wallet'],after['slots']),(before['wallet'],before['slots']))
        self.assertTrue(all(call['name']=='receiveChanges' for call in self.events[-1]))
        html = self.page('settings', form=self.form('settings'), operation='dispersion', ship=yamato, percent=0)
        self.assertIn(u'散布设置已保存', html)
        self.assertEqual(port_store.load_profile(self.path, self.prefs)['shellDispersion'], {yamato:0})
        self.page('settings', form=self.form('settings'), operation='dispersion', ship=yamato, percent=100)
        self.assertNotIn('shellDispersion', self.state())
        html = self.page('settings', form=self.form('settings'), operation='dispersion', ship=yamato, percent=301)
        self.assertIn(u'无法保存', html)
        self.assertNotIn('shellDispersion', self.state())

        self.assertIn(u'航母 RTS 操作指南', html)
        self.assertIn('<option value="3" selected>', html)
        html = self.page('settings', form=self.form('settings'), operation='aiAA', level=5)
        self.assertIn(u'电脑舰防空火力已保存', html)
        self.assertIn('<option value="5" selected>', html)
        self.assertEqual(port_store.load_profile(self.path, self.prefs)['aiAntiAirLevel'], 5)
        html = self.page('settings', form=self.form('settings'), operation='aiAA', level=0)
        self.assertIn(u'无法保存', html)
        self.assertEqual(self.state()['aiAntiAirLevel'], 5)

    def test_player_name_is_validated_saved_and_read_as_unicode(self):
        from native_bootstrap import player_name, player_name_bytes
        name = u'海风 07'
        html = self.page('settings', form=self.form('settings'), operation='playerName', name=name)
        self.assertIn(u'玩家名字已保存', html)
        self.assertIn(u'value="海风 07"', html)
        self.assertEqual(player_name(self.state()),name)
        self.assertEqual(player_name_bytes(self.state()),name.encode('utf-8'))
        self.assertEqual(self.state()['wallet'],self.initial['wallet'])
        encoded = name.encode('utf-8')
        self.assertEqual(self.events, [[dict(name='changeName', data=(chr(len(encoded))+encoded).encode('hex'))]])
        html = self.page('settings', form=self.form('settings'), operation='playerName', name=u'<img>')
        self.assertIn(u'请输入 2–24 个字符', html)
        self.assertEqual(player_name(self.state()),name)
        self.assertEqual(len(self.events),1)

    def test_ship_purchase_and_fleet_after_profile_reload(self):
        tab_a, tab_b = self.form('shop'), self.form('shop')
        self.assertNotEqual(tab_a, tab_b)
        result = self.page('shop', form=tab_a, item=ISHIZUCHI, amount=1)
        self.assertIn(u'已购买', result)
        self.assertIn('data-buy="0"', self.tile(result, ISHIZUCHI))
        self.assertEqual(self.last_delta()['moneyGL'], -7500)
        self.assertEqual(self.last_delta()['freeShipSlots'], -1)
        saved = port_store.load_profile(self.path, self.prefs)
        self.assertEqual(saved['wallet']['gold'], self.initial['wallet']['gold'] - 7500)
        self.assertEqual(saved['slots'], self.initial['slots'] - 1)
        self.assertTrue(dict(saved['ships'])[ISHIZUCHI][0])
        self.assertEqual(saved['hold'][ISHIZUCHI], {4186468272: 1})
        self.assertIn(u'未分配指挥官', self.tile(self.page('profile'), ISHIZUCHI))
        self.assertIn(u'无法完成', self.page('shop', form=tab_b, item=ISHIZUCHI))
        self.assertEqual(self.state(), saved)
        self.assertEqual(len(self.events), 1)

    def test_premium_shop_renewal_replay_and_expiry(self):
        import port_items
        wallet=self.initial['wallet']
        page=self.page('shop')
        self.assertIn(u'高级账号',page)
        for key,days in port_items.PREMIUM_OFFERS.items():
            self.assertIn('data-price="%d"'%port_items.PREMIUM_PRICES[days],self.tile(page,key))
        token=self.form('shop')
        response=self.page('shop',form=token,item=9001,operation='buy')
        self.assertIn(u'已生效',response)
        self.assertEqual(self.last_delta()['moneyGL'],-250)
        self.assertEqual(self.last_delta()['wows_premium'],86400)
        self.assertIn(u'已过期',self.page('shop',form=token,item=9001,operation='buy'))
        self.assertIn(u'无法完成',self.page('shop',form=self.form('shop'),item=9001,amount=2))
        self.page('shop',form=self.form('shop'),item=9003,operation='buy')
        reloaded=port_store.load_profile(self.path,self.prefs)
        self.assertEqual(reloaded['wallet']['gold'],wallet['gold']-900)
        self.assertAlmostEqual(reloaded['wallet']['wowsPremiumLeft'],4*86400,delta=20)
        self.assertEqual(reloaded['activeShip'],self.initial['activeShip'])
        self.assertEqual(reloaded['slots'],self.initial['slots'])
        reloaded['wallet']['gold']=0
        reloaded['wowsPremiumLeftUntil']=1
        db=sqlite3.connect(self.path)
        try:
            with db:
                db.execute('UPDATE dock SET data=? WHERE id=1',
                           (sqlite3.Binary(port_store.codec.dumps(reloaded)),))
        finally:
            db.close()
        self.assertEqual(self.state()['wallet']['wowsPremiumLeft'],0)
        self.assertIn(u'无法完成',self.page('shop',form=self.form('shop'),item=9001))
        self.assertEqual(self.state()['wallet']['gold'],0)

    def test_resource_filter_and_migrated_ship_purchase(self):
        if 635 not in port_arsenal.PRICES:
            self.skipTest('Requires the Napoli extension')
        import port_ships
        sid, currency = port_ships.ARMORY_SHIPS[635]
        self.assertEqual(currency, 'coal')
        armory = self.page('armory')
        self.assertIn('id="currency"', armory)
        self.assertIn('data-currency="coal" data-price="180000"', self.tile(armory, 635))
        self.assertIn('data-currency="steel" data-price="37500"', self.tile(armory, 225))
        self.assertIn('data-currency="freeXP" data-price="750000"', self.tile(armory, 683))
        self.assertNotIn('data-id="%d"' % sid, self.page('shop'))
        self.assertIn(u'无法完成', self.page('shop', form=self.form('shop'), item=sid))
        self.assertEqual(self.state()['wallet'], self.initial['wallet'])
        result = self.page('armory', form=self.form('armory'), item=635)
        self.assertIn(u'已拥有', self.tile(result, 635))
        state = self.state()
        self.assertEqual(state['wallet'], dict(self.initial['wallet'], coal=self.initial['wallet']['coal']-180000))
        self.assertTrue(dict(state['ships'])[sid][0])
        self.assertEqual(state['arsenalRedeemed'], [635])

    def test_arsenal_berth_commander_and_ship_specific_skin(self):
        prices = dict((r['id'], r['price']) for r in port_arsenal.offers(self.initial))
        self.assertIn(u'需要战舰', self.tile(self.page('armory'), 101))
        self.assertIn(u'无法完成', self.page('armory', form=self.form('armory'), item=101))
        self.assertEqual(self.state()['wallet']['steel'], self.initial['wallet']['steel'])
        result = self.page('armory', form=self.form('armory'), item=201)
        self.assertIn(u'已入库', result)
        self.assertIn('data-buy="1"', self.tile(result, 101))
        state = self.state()
        self.assertTrue(dict(state['ships'])[FLINT][0])
        self.assertEqual(state['slots'], self.initial['slots'])
        commander = state['lastCrewID']
        self.assertEqual(state['crews'][2][0][commander], FLINT)
        self.assertEqual(next(r[4] for r in state['crews'][1] if r[0] == commander), 4)
        result = self.page('armory', form=self.form('armory'), item=101)
        self.assertIn(u'已拥有', self.tile(result, 101))
        self.assertIn(u'无法完成', self.page('armory', form=self.form('armory'), item=201))
        saved = port_store.load_profile(self.path, self.prefs)
        self.assertEqual(saved['wallet']['steel'], self.initial['wallet']['steel'] - prices[101])
        self.assertEqual(saved['wallet']['coal'], self.initial['wallet']['coal'] - prices[201])
        self.assertEqual(len(saved['hold'][FLINT]), 2)
        self.assertEqual(saved['arsenalRedeemed'], [201, 101])
        self.assertEqual(saved['wallet']['gold'], self.initial['wallet']['gold'])

    def test_fleet_distinguishes_reserve_space_from_free_ship_slots(self):
        import port_crew
        state = self.state()
        state['slots'] = 27
        capacity, rows, (assigned, basket) = state['crews']
        free = capacity - (len(rows) - len(assigned) - len(basket))
        cid = next(iter(assigned))

        def check(available, total):
            page = port_web.render(state, 'profile', '').decode('utf-8')
            self.assertIn(u'剩余船位 27', page)
            self.assertIn(u'预备队空位 %d / %d' % (available, total), page)

        check(free, capacity)
        port_crew.apply(state, 'DisembarkCrew', dict(crewID=cid))
        check(free - 1, capacity)
        port_crew.apply(state, 'IncreaseBarracksCapacity', {})
        check(free + 3, capacity + 4)
        port_crew.apply(state, 'FireCrew', dict(crewID=cid))
        check(free + 4, capacity + 4)

    def test_native_arp_roster(self):
        import port_arena, port_ships
        pairs = {3555669712:4288849616,3554621136:4287801040,3553572560:4286752464,
                 3555636944:4285703888,3553539792:4279412432,3551442640:4281509584,
                 3522082512:4276266704}
        self.assertEqual(set(pairs),set(port_ships.ARP_ROSTER))
        with sqlite3.connect(self.path) as db:
            self.initial['wallet']['gold'] = 305000
            port_store.save(db,self.initial)
        db.close()
        for sid,captain in pairs.items():
            spec = port_ships.SHIPS[sid]
            self.assertEqual(spec['level'],8)
            cost,hp = (50000,85000) if sid in port_ships.KONGO else (35000,62000)
            if sid==3555669712:
                cost=65000
            tile=self.tile(self.page('shop'),sid)
            self.assertIn(port_ships.ARP_ROSTER[sid]['label'].split(' (',1)[0],tile)
            self.assertIn('data-price="%d"'%cost,tile)
            self.assertIn(format(cost,','),tile)
            before = self.state()
            self.page('shop',form=self.form('shop'),item=sid,operation='buy')
            state = self.state()
            self.assertEqual(state['wallet']['gold'],before['wallet']['gold']-cost)
            self.assertEqual(state['slots'],before['slots']-1)
            self.assertEqual(port_arena.native_ship(state,sid)['hp'],hp)
            _,rows,(assigned,_) = state['crews']
            self.assertEqual([assigned.get(row[0]) for row in rows if row[1]==captain],[sid])
            self.page('shop',form=self.form('shop'),item=sid,operation='buy')
            self.assertEqual(self.state()['wallet'],state['wallet'])
            self.assertEqual(self.state()['crews'],state['crews'])

    def test_musashi_and_red_takao(self):
        import port_items, port_arena, port_ships as p
        self.page('armory',form=self.form('armory'),item=224)
        state = self.state()
        ship = port_arena.native_ship(state,p.MUSASHI)
        self.assertEqual((ship['hp'],ship['crew']),(146220,p.MUSASHI_CAPTAIN))
        self.assertEqual(ship['guns']['delay'],25.)
        self.page('armory',form=self.form('armory'),item=222)
        state = self.state()
        sid = p.ARP_TAKAO
        self.assertEqual(state['hold'][sid][p.RED_TAKAO],1)
        for op in ('InstallPermoflage','UninstallCamouflage','InstallPermoflage'):
            port_items.apply(state,op,dict(shipID=sid,permoflageID=p.RED_TAKAO))
            self.assertEqual(p.RED_TAKAO in dict(state['ships'])[sid][3][1][0],op=='InstallPermoflage')

    def test_arp_yamato_purchase(self):
        import port_arena, arena_effects
        from port_ships import SHIPS, ARP_YAMATO as sid
        before = self.state()
        self.page('armory',form=self.form('armory'),item=221)
        state = self.state()
        self.assertEqual(state['wallet']['freeXP'],before['wallet']['freeXP']-750000)
        self.assertEqual(port_arena.native_ship(state,sid)['hp'],146220)
        self.assertEqual(SHIPS[4276041424]['costXP'],249000)
        armor = arena_effects.CATALOG['armor']
        plates = armor[str(sid)]['3339464400']['plates']
        self.assertEqual(armor['4276041424']['3339464400']['plates']['65597'],410)
        for key,value in ((65597,680),(65600,600),(65602,570),(131138,550),(65595,630),(65593,170)):
            self.assertEqual(plates[str(key)],value)
        stats = port_arena.native_ship(state,sid)
        guns = stats['guns']
        self.assertAlmostEqual(guns['delay'],25)
        self.assertAlmostEqual(guns['delay']*guns['apReloadRatio'],28)
        self.assertEqual(guns['ammoSpread'],{'AP':.10,'HE':.65})
        for ammo in ('3340747472','3343893200'):
            shell = arena_effects.CATALOG['shells'][ammo]
            self.assertEqual((shell['bulletRicochetAt'],shell['bulletAlwaysRicochetAt']),(65.,82.))
        self.assertIsNot(armor[str(sid)],armor['4276041424'])
        _, rows, (assigned, _) = state['crews']
        self.assertEqual([assigned.get(r[0]) for r in rows if r[1]==3855787728], [sid])
        self.page('shop',form=self.form('shop'),item=sid,operation='buy')
        self.assertEqual(self.state()['wallet'],state['wallet'])

    def test_takao_no_finish_purchase_and_locate(self):
        import port_arena
        for offer,sid,currency,price in [(222,3552491216,'coal',125000),(223,3542005456,'steel',12500)]:
            before=self.state()
            self.page('armory',form=self.form('armory'),item=offer)
            state=self.state()
            self.assertEqual(state['wallet'][currency],before['wallet'][currency]-price)
            self.assertIn(sid,state['arpDelivered'])
            self.assertIn(sid,state['crews'][2][0].values())
            self.assertEqual(port_arena.native_ship(state,sid)['hp'],72000)
            self.page('armory',form=self.form('armory'),item=offer)
            self.assertEqual(self.state()['wallet'],state['wallet'])

    def test_hiei_no_finish_purchase_and_locate(self):
        self.check_finishless(3552523984,u'ARP 比叡',50000,85000)
        import port_items, port_arena, arena_balance
        from port_ships import SHIPS
        state = self.state()
        sid = 3552523984
        slots = dict(state['ships'])[sid][3][0]
        state['wallet']['credits'] = 8937500
        for key, (_, slot, _, _, effects) in arena_balance.HIEI_MODS.items():
            self.assertEqual({i for i, ship in SHIPS.items()
                              if port_items.modernization_allowed(ship, slot, key)}, set(arena_balance.KONGO)|{sid})
            port_items.equip_mod(state, 'BuyAndInstallModernization',
                dict(slot=slot, modernizationID=key, currency='CR'), SHIPS[sid], slots)
        self.assertEqual(state['wallet']['credits'], 0)
        stats = port_arena.native_ship(state,sid)
        self.assertEqual(stats['guns']['reloadFactor'], .8)
        self.assertEqual(stats['guns']['radiusFactor'], .8)
        self.assertEqual(stats['acceleration'], (.5, .5))
        self.assertEqual(stats['componentFactors']['SGRudderTime'], .7)
        self.assertTrue(stats['secondaries'])
        self.assertTrue(all(g['radiusFactor']==.35 for g in stats['secondaries']))
        self.assertAlmostEqual(stats['secondaries'][0]['distance']*30,9100)
        self.assertEqual(set(round(g['delay'],1) for g in stats['secondaries']),{2.4,4.8})

    def check_finishless(self,sid,name,price,hp):
        import port_arena
        self.assertIn(name, self.tile(self.page('shop'),sid))
        before = self.state()
        self.page('shop',form=self.form('shop'),item=sid,operation='buy')
        state = self.state()
        self.assertEqual(state['wallet']['gold'],before['wallet']['gold']-price)
        self.assertEqual(state['slots'],before['slots']-1)
        self.assertEqual(dict(state['ships'])[sid][3][1][0],[])
        self.assertEqual(port_arena.native_ship(state,sid)['hp'],hp)
        self.page('shop',form=self.form('shop'),item=sid,operation='buy')
        self.assertEqual(self.state()['wallet'],state['wallet'])
        self.page('shop',form=self.form('shop'),item=sid,operation='locate')
        self.assertEqual(self.state()['activeShip'],sid)
        _, rows, (assigned, _) = self.state()['crews']
        params = {3552523984:4283606736,3552491216:4278363856}[sid]
        self.assertEqual([assigned.get(r[0]) for r in rows if r[1]==params], [sid])

    def test_refit_shop_delivery_and_location(self):
        import port_ships
        if not port_ships.REFITS:
            self.skipTest('requires the imported surface ships')
        db = sqlite3.connect(self.path)
        try:
            state = port_store.read(db)
            state['wallet']['gold'] = 66875
            state['slots'] = 11
            port_store.save(db, state)
            db.commit()
        finally:
            db.close()
        page = self.page('shop')
        self.assertIn(u'<span>11</span>试验舰', page)
        self.assertEqual(len(re.findall(r'<article [^>]*data-group="refit"', page)), 11)
        san_juan = self.tile(page, 3276716016)
        self.assertIn(u'圣胡安', san_juan)
        self.assertIn('data-price="2275"', san_juan)
        self.assertIn('data-level="7"', san_juan)
        for sid, plan in sorted(port_ships.REFITS.items()):
            tile = self.tile(page, sid)
            self.assertIn(plan['code'], tile)
            self.assertIn(u'试验舰 · ', tile)
            self.assertIn('data-group="refit"', tile)
            mime, data = self.request('/art/s%d.png'%sid)
            self.assertEqual(mime, 'image/png')
            self.assertTrue(data.startswith('\x89PNG\r\n\x1a\n'))
            result = self.page('shop', form=self.form('shop'), item=sid, operation='buy')
            self.assertIn(u'已购买', result)
            self.assertIn('data-locate="1"', self.tile(result, sid))
            self.assertIn(u'无法完成', self.page('shop', form=self.form('shop'), item=sid, operation='buy'))
        for sid in port_ships.REFITS:
            self.page('shop', form=self.form('shop'), item=sid, operation='locate')
            self.assertEqual(self.state()['activeShip'], sid)
        state = self.state()
        self.assertEqual((state['wallet']['gold'], state['slots']), (0, 0))

    def test_distinct_enterprises_can_be_found_after_purchase_without_paying_twice(self):
        import struct
        import port_ships
        ids=(3762272240,3751786480)
        page=self.page('shop')
        for sid,edition in zip(ids,(u'原版编号',u'新版编号')):
            spec=port_ships.SHIPS[sid]
            card=self.tile(page,sid)
            self.assertIn(spec['index'],card)
            self.assertIn(edition,card)
            self.assertIn(u'企业',card)
            self.assertIn(u'尚未入港',self.page('shop',form=self.form('shop'),item=sid,operation='locate'))
            before=self.state()
            result=self.page('shop',form=self.form('shop'),item=sid,operation='buy')
            self.assertIn(u'已购买',result)
            self.assertIn('data-locate="1"',self.tile(result,sid))
            now=self.state()
            self.assertEqual(now['wallet']['gold'],before['wallet']['gold']-port_ships.shop_price(spec))
            self.assertEqual(now['slots'],before['slots']-1)
            self.assertTrue(dict(now['ships'])[sid][0])
            self.assertEqual(self.events[-1][-1]['name'],'receiveActiveShip')
            self.assertEqual(struct.unpack('<I',self.events[-1][-1]['data'].decode('hex'))[0],sid)
            self.assertIn(u'无法完成',self.page('shop',form=self.form('shop'),item=sid,operation='buy'))
            self.assertEqual(self.state(),now)
        profile = self.page('profile')
        for sid in ids:
            tile = self.tile(profile, sid)
            self.assertIn(u'企业', tile)
            self.assertIn('<div class="note">%s' % port_ships.SHIPS[sid]['index'], tile)
        self.assertIn(u'搜索名称或编号', profile)
        saved=self.state()
        for sid in ids+ids[1:]:
            result=self.page('shop',form=self.form('shop'),item=sid,operation='locate')
            self.assertIn(u'已请求选中',result)
            self.assertEqual(self.events[-1],[{'name':'receiveActiveShip','data':struct.pack('<I',sid).encode('hex')}])
            self.assertEqual(self.state(),dict(saved,activeShip=sid))

    def test_tabs_quantities_repeat_submission_and_sale(self):
        tab_a, tab_b = self.form('armory'), self.form('armory')
        inventory_tab = self.form('inventory')
        self.assertNotEqual(tab_a, tab_b)
        initial = self.initial['storage'][CAMOUFLAGE]
        result = self.page('armory', form=tab_a, item=CAMOUFLAGE, amount=3)
        self.assertIn(u'已入库', result)
        self.assertIn(u'× 3', result)
        self.assertEqual(self.last_delta()['moneyCR'], -22500)
        self.assertEqual(self.last_delta()['storage'][CAMOUFLAGE], initial + 3)
        result = self.page('armory', form=tab_a, item=CAMOUFLAGE, amount=3)
        self.assertIn(u'页面已过期或已提交', result)
        self.assertEqual(len(self.events), 1)
        self.assertIn(u'已入库', self.page('armory', form=tab_b, item=ZULU, amount=4))
        self.assertEqual(self.last_delta()['moneyGL'], -32)
        self.assertIn(u'已出售', self.page('inventory', form=inventory_tab, item=CAMOUFLAGE, amount=2))
        self.assertEqual(self.last_delta()['moneyCR'], 7500)
        saved = self.state()
        self.assertEqual(saved['storage'][CAMOUFLAGE], initial + 1)
        self.assertEqual(saved['storage'][ZULU], self.initial['storage'][ZULU] + 4)
        self.assertEqual(saved['wallet']['credits'], self.initial['wallet']['credits'] - 15000)
        self.assertEqual(saved['wallet']['gold'], self.initial['wallet']['gold'] - 32)
        self.assertEqual(len(self.events), 3)

    def test_invalid_quantity_and_insufficient_inventory_do_not_charge(self):
        before = self.state()
        for page, key, count in (('armory', CAMOUFLAGE, 0), ('armory', CAMOUFLAGE, 101),
                                 ('inventory', CAMOUFLAGE, 21), ('armory', 201, 2),
                                 ('shop', ISHIZUCHI, 2)):
            result = self.page(page, form=self.form(page), item=key, amount=count)
            self.assertIn(u'无法完成', result)
            self.assertEqual(self.state(), before)
        self.assertEqual(self.events, [])

    def test_empty_wallet_and_sale_of_last_units(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                state = port_store.read(db)
                state['wallet'].update(gold=0, credits=0, steel=0, coal=0)
                port_store.save(db, state)
        finally:
            db.close()
        before = self.state()
        for page, item in (('shop', ISHIZUCHI), ('armory', 201), ('armory', CAMOUFLAGE)):
            self.assertIn(u'无法完成', self.page(page, form=self.form(page), item=item))
            self.assertEqual(self.state(), before)
        self.assertEqual(self.events, [])
        balance = before['storage'][CAMOUFLAGE]
        result = self.page('inventory', form=self.form('inventory'), item=CAMOUFLAGE, amount=balance)
        self.assertIn(u'已出售', result)
        self.assertNotIn('data-id="%d"' % CAMOUFLAGE, result)
        self.assertEqual(self.last_delta()['storage'][CAMOUFLAGE], 0)
        self.assertEqual(self.state()['wallet']['credits'], 3750 * balance)
        self.assertEqual(self.state()['storage'].get(CAMOUFLAGE, 0), 0)

    def test_division_web_management(self):
        def post(action,view='recruit',**params):
            return self.page('division?view='+view,action=action,form=self.form('division'),**params)
        before=self.state()
        self.assertIn('href="/division"',self.page('asymmetric'))
        self.assertIn(u'免费创建军团',self.page('division'))
        self.assertIn(u'北海',post('create',name=u'北海',tag='NAVY'))
        self.assertIn('for="tab-recruit"',self.page('roster'))
        self.assertIn(u'不能超过',post('refresh',level=11))
        cards=post('refresh',kind='Battleship',level=8)
        self.assertEqual(cards.count('<article'),6)
        self.assertIn('data-wait="4"',cards)
        self.assertIn(u'请等待',post('refresh',level=9))
        rows=self.state()['localClan']['recruitment']['rows']
        uid=rows[0]['uid']
        oldtoken=self.form('division')
        self.page('division',form=oldtoken,action='recruit',role='sniper',callsign='Vega',uid=uid)
        self.assertIn(u'已提交',self.page('division',form=oldtoken,action='deploy',uid=uid))
        self.assertIn(u'名单已更新',post('recruit',uid=uid))
        self.assertIn(u'僚舰 01',post('deploy','team',uid=uid))
        self.assertIn('Orion',post('edit','members',uid=uid,role='push',callsign='Orion',replacement=rows[1]['uid']))
        self.assertEqual(self.state()['localClan']['officers'][0]['sid'],rows[1]['sid'])
        self.assertNotIn('Orion',self.page('division?view=members&kind=Cruiser'))
        self.assertIn('Orion',self.page('division?view=members&status=active&rank=8'))
        self.assertIn(u'已暂停',post('toggle','team',standby='yes'))
        self.assertIn(u'已恢复',post('toggle','team',standby='no'))
        post('reserve','members',uid=uid)
        post('release','members',uid=uid)
        self.assertEqual(len(self.state()['localClan']['officers']),1)
        post('release','members',uid=uid,confirm='yes')
        state=self.state()
        self.assertEqual(state['localClan']['officers'],[])
        for key in ('ships','slots','activeShip','crews'):
            self.assertEqual(state[key],before[key])
        self.assertEqual(state['wallet']['credits'],before['wallet']['credits'])
        self.assertIn(u'军团总部',self.page('division?view=base'))
        post('donate','base',oil=100)
        post('build','base',facility='academy',level=0)
        self.assertEqual(self.state()['localClan']['oil'],0)
        post('claim','base')
        self.assertEqual(self.state()['wallet']['eliteXP'],before['wallet']['eliteXP']+500)
        self.page('roster',form=self.form('roster'),action='claim')
        self.assertEqual(self.state()['wallet']['eliteXP'],before['wallet']['eliteXP']+500)

    def test_native_clan_office_shares_prices_and_members_with_f8(self):
        import port_division as dv
        import port_ships
        self.addCleanup(setattr,dv,'ARP_CHANCE',dv.ARP_CHANCE)
        dv.ARP_CHANCE=100
        self.page('roster',form=self.form('roster'),action='create',name='Fleet',tag='QA')
        html=self.page('roster')
        for tab in ('base','recruit','team','members'):
            self.assertIn('for="tab-'+tab+'"',html)
            self.assertIn('id="pane-'+tab+'"',html)
            self.assertIn('#tab-%s:checked~main #pane-%s'%(tab,tab),html)
        token=re.search('id="pane-recruit".*?name="form" value="([^"]+)"',html,re.S).group(1)
        path='roster?view=recruit'
        balance=self.state()['wallet']['coal']
        cards=self.page('roster',officeView='recruit',form=token,action='refresh',kind='Cruiser',level=9)
        self.assertIn('id="tab-recruit" checked',cards)
        self.assertIn('body class="roster"',cards)
        self.assertIn('action="/roster?view=recruit"',cards)
        self.assertIn(u'ARP · 稀有',cards)
        self.assertIn(u'5,000 煤炭',cards)
        self.assertIn(u'ARP · 稀有',self.page('division'))
        rows=self.state()['localClan']['recruitment']['rows']
        uid=next(o['uid'] for o in rows if o['sid'] in port_ships.ARP_CREWS)
        token=self.form(path)
        bought=self.page(path,form=token,action='recruit_deploy',uid=uid,callsign='Fog')
        self.assertIn(u'扣除 5,000 煤炭',bought)
        self.assertIn(u'已提交',self.page(path,form=token,action='recruit_deploy',uid=uid))
        self.assertEqual(self.state()['wallet']['coal'],balance-5000)
        self.assertIn('Fog',self.page('division?view=team'))
        self.assertIn('Fog',self.page('roster?view=team'))
        page='roster?view=members'
        self.assertIn(u'已调回预备队',self.page(page,form=self.form(page),action='reserve',uid=uid))
        self.assertIn(u'预备 1',self.page('roster'))
        self.assertEqual(self.state()['wallet']['coal'],balance-5000)

    def test_chinese_clan_and_oil_donation(self):
        name, about = u'远洋舰队', u'本地测试军团'
        result = self.page('roster', form=self.form('roster'), action='create',
                           name=name, tag='Sea1', about=about)
        self.assertIn(name, result)
        self.assertIn('[SEA1]', result)
        self.assertIn(about, self.page('roster/base'))
        self.page('roster', form=self.form('roster'), action='donate', oil=100)
        saved = port_store.load_profile(self.path, self.prefs)
        self.assertEqual(saved['localClan']['name'].decode('utf-8'), name)
        self.assertEqual(saved['localClan']['oil'], 100)
        self.assertEqual(saved['wallet']['credits'], self.initial['wallet']['credits'] - 10000)
        self.assertEqual(self.last_delta()['moneyCR'], -10000)


if __name__ == '__main__':
    unittest.main()
