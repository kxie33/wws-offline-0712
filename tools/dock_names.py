"""Audit names used by an installed 1219756 dock and build local gettext overlays.

Run against the player's own clients. No localization archives are distributed.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from arp_roster import params
from hiei_ui import mo_read, mo_write, container_text

MOD = Path('client/bin/1219756/res_mods/0.7.12.0')
CUSTOM = {
    'PJSB700':('PJSB700_ARP_Yamato','ARP Yamato'),
    'PJSB701':('PJSB701_ARP_Musashi','ARP Musashi'),
    'PJSA711':('PJSA711_ARP_Sekiryu','ARP Sekiryu'),
    'PGSC999':('PGSC999_Siegfried_E','Siegfried E'),
}
ZH = {
    'PJSB700':'ARP 大和','PJSB701':'ARP 武藏','PJSA711':'ARP 赤龙','PGSC999':'齐格飞 E',
    'PJSB705':'ARP 金刚','PJSB706':'ARP 雾岛','PJSB799':'ARP 雾岛','PJSB707':'ARP 榛名',
    'PJSB708':'ARP 比叡','PJSC705':'ARP 妙高','PJSC707':'ARP 足柄','PJSC709':'ARP 羽黑',
    'PJSC737':'ARP 那智','PJSC708':'ARP 高雄','PJSC718':'ARP 摩耶',
    'PASA510':'马耳他','PASC998':'克利夫兰','PASX003':'自由号','PASX005':'圣克莱尔',
    'PJSB888':'诸神黄昏','PJSB878':'净化之火','PGSB504':'联合力量','PGSC004':'多恩之十字',
    'PJSB909':'玄冥','PXSA002':'空军','PXSA001':'德国空军','PRSC920':'彼得罗巴甫洛夫斯克',
    'PFSC819':'BA 乌特纳皮什提姆','PRSB819':'BA 气垫船','PISB818':'BA 比纳',
    'PZSD718':'碎舰者','PRSD105':'愤怒（旧版）','PXSB003':'齐卡萨',
}
MODULES = {
    '_Hull':('船体','Hull'),'_Engine':('推进系统','Engine'),'_Suo':('火控系统','Fire control'),
    '_Artillery':('主炮组','Main battery'),'_Torpedoes':('鱼雷发射管','Torpedo tubes'),
    '_FlightControl':('飞行控制','Flight control'),'_Fighter':('战斗机','Fighter'),
    '_DiveBomber':('轰炸机','Dive bomber'),'_TorpedoBomber':('鱼雷机','Torpedo bomber'),
}
CREW = {
    'KONGOU':'金刚','KIRISHIMA':'雾岛','KIRISHIMA_BEAR':'雾岛（与太郎）','HARUNA':'榛名',
    'HIEI':'比叡','ASHIGARA':'足柄','NACHI':'那智','HAGURO':'羽黑','MYOKO':'妙高',
    'TAKAO':'高雄','MAYA':'摩耶','GUNZOU':'千早群像','IONA':'伊欧娜','YAMATO':'大和','MUSASHI':'武藏',
}
HARDPOINTS = {'D':'射击指挥仪','F':'测距仪','R':'雷达','C':'弹射器','GM':'主炮',
              'GS':'副炮','GA':'防空炮','GT':'鱼雷发射管'}
GUN_LABELS={'GM':'IDS_MODULE_MAIN_GUN','GS':'IDS_MODULE_ATBA_GUN',
            'GA':'IDS_MODULE_AIR_DEFENSE','GT':'IDS_MODULE_TORPEDO_TUBE'}
AMMO_LABELS={'AB':'IDS_TORPEDOBOMBER','AD':'IDS_DIVEBOMBER','AF':'IDS_FIGHTER',
             'AS':'IDS_CONSUME_SCOUT','AX':'IDS_HELP_AVIATION','PB':'IDS_BOMBS',
             'PT':'IDS_DOCK_AMMO_TITLE_TORPEDO','PM':'IDS_NAVAL_MINES',
             'PD':'IDS_DEPTH_CHARGES','PP':'IDS_HELP_WEAPONS'}
CJK = re.compile(r'[\u3400-\u9fff]')
WEAPON = re.compile(r'^P[A-Z](?:G[AMST]|P[A-Z]|U[ATFIBDS]|A[A-Z])\d')
PROTECTED = re.compile(r'^PJ(?:PA9\d\d|PT13\d)_')


def key(name):
    return 'IDS_'+name.upper()


def chinese_equipment(text, code):
    """Translate equipment terms, retaining dimensions, model marks and custom shell names."""
    if '<' in text or '%' in text:
        return text
    text=re.sub(r'(?<=\d)[ \u00a0]*mm\b',' 毫米',text,flags=re.I)
    if PROTECTED.match(code):
        return text
    text=re.sub(r'\bType\s*(\d+)\b',r'\1 式',text)
    text=re.sub(r'\bType ([A-Z]\d+)\b',r'\1 型',text)
    text=re.sub(r'\b(\d+)(?:st|nd|rd|th) Year Type\b',r'\1 年式',text)
    text=re.sub(r'\bmod\.\s*(\d+|[IVX]+)\b',r'改 \1',text,flags=re.I)
    text=re.sub(r'\bMle\s+(\d+)\b',r'\1 型',text)
    text=text.replace(' or ',' 或 ')
    for term,word in (('Bofors','博福斯'),('Oerlikon','厄利孔'),('Vickers','维克斯'),
                      ('tubes lance-torpilles','鱼雷发射管'),('tube lance-torpilles','鱼雷发射管'),
                      ('Torpedorohr','鱼雷发射管'),('Torpedo tubes','鱼雷发射管'),
                      ('Mitsubishi','三菱'),('Nakajima','中岛'),('Kawanishi','川西'),
                      ('Aichi','爱知'),('Grumman','格鲁曼'),('Douglas','道格拉斯'),
                      ('Yokosuka','横须贺'),('Curtiss','柯蒂斯'),('Boeing','波音'),
                      ('Martin ','马丁 '),('Vought','沃特'),('Messerschmitt','梅塞施米特'),
                      ('Junkers','容克斯'),('Dewoitine','德瓦蒂纳'),('Kawasaki','川崎')):
        text=text.replace(term,word)
    if code[2:4]=='PA' and not any(s in text for s in ('穿甲弹','高爆弹')):
        text=re.sub(r'\b(HE|AP|SAP)(?:/(?:HC|SC))?\b',
                    lambda m:{'HE':'高爆弹','AP':'穿甲弹','SAP':'半穿甲弹'}[m[1]]+'（'+m[0]+'）',text)
    return text


def inventory(server):
    def data(name):
        return json.loads((server/'data'/(name+'.json')).read_bytes())
    ships={v['index']:v for v in list(data('ships').values())+list(data('ship-extensions')['port'].values())}
    for code,(name,_) in CUSTOM.items():
        ships[code]=dict(name=name,modules={})
    records=json.loads((server/MOD/'content/offline_ships.json').read_bytes())['records']
    original=params(server/'client','1219756')
    mounts=set()
    shells={}
    metadata={}
    units={}
    for name,entry in original.items():
        kind=getattr(getattr(entry,'typeinfo',None),'type',None)
        if kind in ('Gun','Director','Finder','Radar','Catapult'):
            mounts.add(name.upper())
        if kind in ('Projectile','Aircraft'):
            shells[name.upper()]=name.upper()
            metadata[name.upper()]=(getattr(entry,'ammoType',None),getattr(entry,'bulletDiametr',0))
        if kind=='Ship':
            for block in vars(entry).values():
                for hp,part in getattr(block,'__dict__',{}).items():
                    if hp.startswith('HP_') and getattr(part,'name',None):
                        mounts.add(part.name.upper())
    for name,record in records.items():
        if record.get('typeinfo',{}).get('type')=='Projectile':
            shells[name.upper()]=record['name'].upper()
        for component in record.get('$components',{}).values():
            if not isinstance(component,dict):
                continue
            for hp,mount in component.get('$set',{}).items():
                if hp.startswith('HP_') and isinstance(mount,dict):
                    title=mount.get('$set',{}).get('name')
                    if not title:
                        continue
                    mounts.add(title.upper())
                    category={'GM':'_Artillery','GT':'_Torpedoes'}.get(title[2:4])
                    if category:
                        units.setdefault((name,category),title.upper())
    skins=defaultdict(set)
    items=data('items')
    for code,ship in ships.items():
        for item in ship.get('permoflages',[]):
            name=items.get(str(item),{}).get('name')
            if name:
                skins[name].add(code)
    for item in items.values():
        if item.get('kind') in ('Skin','Permoflage') and item.get('name'):
            skins.setdefault(item['name'],set())
    tree=data('modern-tech-tree')
    reference={row['name']:row['title'] for section in ('ships','goldShips') for row in tree[section].values()}
    by_name=defaultdict(set)
    by_code=defaultdict(set)
    for name in reference:
        code,_,suffix=name.partition('_')
        by_name[code[2:4],suffix].add(code)
        by_code[code].add(name)
    # Some imported carriers and Dutch/Spanish branches used the old nation's
    # spare IDs. Never borrow the translation of a different ship at that ID.
    aliases={}
    for code,ship in ships.items():
        if by_code[code]-{ship['name']}:
            other=by_name[code[2:4],ship['name'].partition('_')[2]]-{code}
            if len(other)==1:
                aliases[code]=next(iter(other))
    return ships,records,mounts,shells,units,skins,metadata,reference,aliases


def ammo_label(code, info, out, simplified):
    kind=code[2:4]
    ammo,diameter=info
    if kind=='PA' and ammo in ('AP','HE'):
        label=out.get('IDS_DOCK_AMMO_TITLE_'+ammo,ammo)
    else:
        label=out.get(AMMO_LABELS.get(kind,'')) or out.get('IDS_HELP_WEAPONS','Weapon')
    if kind in ('PA','PT') and diameter:
        return '%g %s %s'%(round(diameter*1000,1),'毫米' if simplified else 'mm',label)
    if kind=='PB' and ammo in ('AP','HE'):
        return ammo+' '+label
    if kind.startswith('A'):
        model=re.search(r'(?:^|_)([A-Z]{1,3}\d+[A-Z0-9-]*)(?:_|$)',code[8:])
        if model:
            return label+' '+model[1]
    return label


def catalog(inventory, lang, base, zh, modern, english):
    ships,records,mounts,shells,units,skins,metadata,reference,aliases=inventory
    out=base.copy()
    simplified=lang in ('zh_cn','zh_sg','zh')
    labels={}
    for code,ship in ships.items():
        lookup=aliases.get(code,code)
        text=base.get(key(code)) or modern.get(key(lookup)) or english.get(key(lookup))
        if simplified:
            if not CJK.search(text or '') and CJK.search(modern.get(key(lookup),'')):
                text=modern[key(lookup)]
            text=ZH.get(code,text)
        elif code in CUSTOM:
            text=CUSTOM[code][1]
        if not text:
            text=zh[key(code)]
        labels[code]=text
        for k in (key(code),key(code)+'_FULL',key(code)+'_SHORT',key(ship['name'])):
            if k not in out or (simplified and (code in ZH or
                    (CJK.search(text) and not CJK.search(out[k]) and not out[k].isdigit()))):
                out[k]=text
    # The reference page can also show the *other* ship. Its full name is
    # unambiguous even when two different clients have reused a short index.
    for name,title in reference.items():
        lookup=key(name.partition('_')[0])
        out.setdefault(key(name),modern.get(lookup) or english.get(lookup) or title)
    for name,owners in skins.items():
        k=key(name)
        if k not in out:
            prefix=labels[next(iter(owners))]+' · ' if len(owners)==1 else ''
            out[k]=(out.get(key(name.split('_')[0])) or modern.get(k) or
                    modern.get('IDS_TITLE_'+name.upper()) or prefix+out.get('IDS_PERMOFLAGE','Camouflage'))
    for internal,display in sorted(shells.items()):
        value=next((v for v in (out.get(key(display)),modern.get(key(display)),english.get(key(display)),
                                zh.get(key(display))) if v and v!='gag'),None)
        if not value and internal in metadata:
            value=ammo_label(display,metadata[internal],out,simplified)
        if value:
            for k in (key(internal),key(display)):
                if not out.get(k) or out[k]=='gag':
                    out[k]=value
    for name in sorted(mounts):
        k=key(name)
        text=modern.get(k)
        if not out.get(k):
            out[k]=text or english.get(k) or zh.get(k) or ''
        if out[k] in ('','gag') and name[2:4] in GUN_LABELS:
            out[k]=out.get(GUN_LABELS[name[2:4]]) or HARDPOINTS[name[2:4]]
        if simplified and not out[k]:
            tag=name[2:4] if name[2]=='G' else name[2]
            if tag in HARDPOINTS:
                out[k]=('潜望镜' if 'PERISCOPE' in name else HARDPOINTS[tag])
        if not out[k]:
            del out[k]
    for code,ship in ships.items():
        for unit in ship['modules'].values():
            name,role=unit['name'],unit['type']
            k=key(name)
            template=records.get(name,{}).get('$template','')
            gun=units.get((ship['name'],role))
            fallback=out.get(key(role.lstrip('_'))) or MODULES[role][0 if simplified else 1]
            if out.get(k)=='gag':
                out[k]=labels[code]+' · '+fallback
            if simplified and role=='_Hull' and (code in ZH or not CJK.search(out.get(k,''))):
                suffix=re.search(r' (\([A-Z]\)|\d+-\d+)$',out.get(k,''))
                out[k]=labels[code]+' · '+fallback+(suffix[0] if suffix else '')
            if simplified and role=='_Engine' and out.get(k)=='PowerCube':
                out[k]='动力核心'
            if k in out:
                continue
            if gun and key(gun) in out:
                out[k]=out[key(gun)]
            elif role in ('_Fighter','_DiveBomber','_TorpedoBomber') and out.get(key(template)):
                out[k]=out[key(template)]
            else:
                out[k]=modern.get(k) or (labels[code]+' · '+fallback)
    if simplified:
        for k,value in list(out.items()):
            if not k.startswith('IDS_'):
                continue
            code=k[4:]
            if (WEAPON.match(code) or code.endswith(('_ART','_TORP')) or
                    (code.startswith('TITLE_') and PROTECTED.match(code[6:]))) and not code.endswith(('_DESCRIPTION','_DESCR')):
                if code.startswith('TITLE_'):
                    code=code[6:]
                text=modern.get(k)
                if (text and code[2]=='G' and not CJK.search(value) and CJK.search(text)
                        and re.findall(r'^\d+',value)==re.findall(r'^\d+',text)):
                    value=text
                out[k]=chinese_equipment(value,code)
            elif code.startswith('DOGTAG_') and code.endswith('_NAME') and not CJK.search(value) and CJK.search(modern.get(k,'')):
                out[k]=modern[k]
        for code,name in CREW.items():
            for prefix,display in [('IDS_',name),('IDS_SOUND_MOD_ARPEGGIO_','ARP '+name)]:
                if prefix+code in out:
                    out[prefix+code]=display
        for code,name in [('PXY002_AGGGR','万圣节特殊消耗品'),('PXY011_SONARSEARCH','水声搜索'),('PXY015_SPEEDBOOSTERH18','引擎增压 I'),
                          ('PXY115_SPEEDBOOSTERH18PREMIUM','引擎增压 II')]:
            for prefix in ('IDS_','IDS_DOCK_CONSUME_TITLE_'):
                if out.get(prefix+code)=='gag':
                    out[prefix+code]=name
        container_text(out)
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server',type=Path)
    parser.add_argument('modern',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--build',default='13699633')
    parser.add_argument('--languages',nargs='+',default=['zh_cn'])
    args=parser.parse_args()
    legacy=args.server/'client/bin/1219756/res'
    modern=args.modern/'bin'/args.build/'res'
    dataset=inventory(args.server)
    def path(root,lang):
        return root/'texts'/lang/'LC_MESSAGES/global.mo'
    zh=mo_read(path(args.server/MOD,'zh_cn'))
    english=mo_read(path(modern,'en'))
    locales=sorted(p.name for p in (legacy/'texts').iterdir() if path(legacy,p.name).is_file())
    for lang in locales:
        if 'all' not in args.languages and lang not in args.languages:
            continue
        src=path(args.server/MOD,lang)
        base=mo_read(src if src.is_file() else path(legacy,lang))
        newer=path(modern,'zh_sg' if lang in ('zh','zh_cn') else lang)
        translated=mo_read(newer) if newer.is_file() else {}
        out=catalog(dataset,lang,base,zh,translated,english)
        file=path(args.output/MOD,lang)
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_bytes(mo_write(out))
        if mo_read(file)!=out or not set(base)<=set(out):
            raise ValueError('Locale verification failed: '+lang)
        ships,records,mounts,shells,_,skins,_,reference,_=dataset
        required=[key(row['name']) for row in ships.values()]
        required.extend(key(name) for name in reference)
        required.extend(key(name) for name in skins)
        required.extend(key(t['name']) for v in ships.values() for t in v['modules'].values())
        required.extend(key(m) for m in mounts if m[2]=='G')
        required.extend(key(m) for m in shells)
        for n,r in records.items():
            if r.get('typeinfo',{}).get('type')=='Projectile':
                required.extend([key(n),key(r['name'])])
        missing=[k for k in required if not out.get(k) or out[k]=='gag']
        if missing:
            raise ValueError((lang,len(missing),missing[:12]))
        print(lang,len(ships),'ships,',len(mounts),'mounts,',len(shells),'munitions/aircraft,',
              len(out)-len(base),'added,',sum(out[k]!=v for k,v in base.items()),'updated')


if __name__=='__main__':
    main()
