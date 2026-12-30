"""Append the shared balance rules to a 1219756 offline overlay (Python 2)."""
import base64
import hashlib
import json
import marshal
import os
import zipfile
import sys
from native_script_codec import decode, wrap

HOOK = """
_balance_original_load = load
_balance_previous = {}

def _balance_modernization(ident, template, owners=None):
    if owners is None:
        name, slot, _, price, effects = ARP_MODS[ident]
        owners = arp_mod_owners(ident)
    elif ident in UNIQUE_MODS:
        name, slot, _, price, effects, _ = UNIQUE_MODS[ident]
    else:
        name, slot, _, price, effects, _ = XI_MODS[ident]
    attrs = dict(template)
    for key in _LOWER | _HIGHER:
        if key in attrs:
            attrs[key] = 1.
    # The dock previews a module in its declared slot, even before purchase.
    # Native slots extend to the highest applicable index on this ship.
    attrs.update(name=name, index=name[:6], id=ident, slot=slot, costCR=price,
                 costGold=-1, ships=owners, excludes=[],
                 nation=[], group=[], shiplevel=[], shiptype=[])
    attrs.update((k,v) for k,v in effects.items() if not k.startswith('xi'))
    return attrs

def _balance_load(*args, **kwargs):
    result = _balance_original_load(*args, **kwargs)
    current = {}
    premiums = []
    def fields(obj):
        return obj if isinstance(obj, dict) else getattr(obj, '__dict__', {})
    for record in GameParams.data.itervalues():
        values = fields(record)
        code = values.get('index')
        if isinstance(code, basestring) and code in NA_PREMIUM and code not in NATIVE_COAL:
            premiums.append(record)
        if 'Skills' not in values and values.get('index') not in _balance_items:
            continue
        current[id(record)] = record
        if id(record) in _balance_previous:
            continue
        if values.get('index', '') in _balance_items:
            variant = UNIQUE_VARIANTS.get(values['index'])
            if variant in GameParams.data and variant not in values['ships']:
                values['ships'] = list(values['ships'])+[variant]
            for key in _LOWER | _HIGHER:
                if key in values:
                    values[key] = upgrade(key, values[key], values['index'])
        for row in fields(values.get('Skills')).itervalues():
            if id(row) in current:
                continue
            current[id(row)] = row
            attrs = fields(row)
            for key, value in attrs.items():
                attrs[key] = skill(key, value)
    _balance_previous.clear()
    _balance_previous.update(current)
    # Copy just the affected branches. Other Kongo variants share stock records.
    def replace_fields(original, **changes):
        attrs = dict(fields(original))
        attrs.update(changes)
        if isinstance(original, dict):
            return attrs
        clone = GPData()
        clone.__dict__.update(attrs)
        return clone

    name = 'PJSB708_Hiei_Arpeggio'
    ship = GameParams.data[name]
    slots = fields(ship)['ShipAbilities']
    fourth = fields(slots)['AbilitySlot3']
    def publish(key, obj):
        ident = fields(obj)['id']
        if ident in GameParams.dataByID and fields(GameParams.dataByID[ident])['name'] != key:
            raise ValueError('Conflicting Hiei parameter ID')
        GameParams.data[key] = GameParams.dataByID[ident] = obj

    if 'PGSC999_Siegfried_E' not in GameParams.data:
        base = GameParams.data['PGSC508_Prinz_Eugen']
        hull = replace_fields(fields(base)['A_Hull'],health=42500.,maxSpeed=40.,
            model='content/gameplay/germany/ship/cruiser/GSC315_Siegfried_1945_weapon/GSC315_Siegfried_1945_weapon.model')
        guns = fields(base)['A1_Artillery']
        edits = {k:replace_fields(v,shotDelay=15.,model='content/gameplay/xi/' +
                 ('RGR2023_Uran_Launcher.model' if k=='HP_GGM_4' else 'BGM163_12in_X_35_MK_VIII.model')) for k,v in fields(guns).items()
                 if k.startswith('HP_') and 'shotDelay' in fields(v)}
        upgrades = replace_fields(fields(base)['ShipUpgradeInfo'],costGold=1,costXP=0,costCR=0)
        publish('PGSC999_Siegfried_E',replace_fields(base,index='PGSC999',id=3247355696,
            name='PGSC999_Siegfried_E',level=11,group='special',ShipUpgradeInfo=upgrades,
            A_Hull=hull,A1_Artillery=replace_fields(guns,maxDist=20000.,**edits),
            battleLevels=replace_fields(fields(base)['battleLevels'],PVP=[11,10,9],COOPERATIVE=[11,10,9])))
    if not fields(fourth)['abils']:
        event = GameParams.data['PXY321_Invulnerable_PVP']
        mode = replace_fields(fields(event)['H2018_PVP'], **KLEIN)
        publish(KLEIN_NAME, replace_fields(event, id=KLEIN_ID, index='PXY322', name=KLEIN_NAME,
                                          Default=mode, H2018_PVP=mode))
        for ident,(source,key,spec) in HIEI_ABILITIES.items():
            base = GameParams.dataByID[source]
            original = 'B_Japan_Gold' if ident==NANO_PREMIUM else 'Default'
            if ident in (REBUILD, REBUILD_PREMIUM):
                original = next(variant for item,variant in fields(fields(slots)['AbilitySlot1'])['abils']
                                if fields(GameParams.data[item])['id']==source)
            flavor = replace_fields(fields(base)[original], **spec)
            publish(key, replace_fields(base, name=key, index=key[:6], id=ident,
                                        Default=flavor, Hiei=flavor))
        repairs = [(HIEI_ABILITIES[i][1],'Hiei') for i in (REBUILD, REBUILD_PREMIUM)]
        choices = [[(HIEI_ABILITIES[i][1],'Hiei') for i in (NANO,NANO_PREMIUM)], repairs,
                   [(HIEI_ABILITIES[HIEI_RADAR][1],'Hiei')], [(KLEIN_NAME,'H2018_PVP')]]
        changed = {}
        for i,items in enumerate(choices):
            key = 'AbilitySlot%d'%i
            changed[key] = replace_fields(fields(slots)[key], abils=items)
        updates = dict(ShipAbilities=replace_fields(slots, **changed))
        captain = GameParams.data['PJW010_Hiei']
        skills = fields(captain)['Skills']
        alert = replace_fields(fields(skills)['EmergencyTeamCooldownModifier'], reloadCoefficient=.6)
        supply = replace_fields(fields(skills)['SuperintendentModifier'], additionalConsumables=3)
        skills = replace_fields(skills, EmergencyTeamCooldownModifier=alert, SuperintendentModifier=supply)
        captain = replace_fields(captain, Skills=skills)
        publish('PJW010_Hiei',captain)
        _balance_previous[id(captain)] = captain
        updates['level'] = 8
        updates['battleLevels'] = replace_fields(fields(ship)['battleLevels'],
                                                PVP=[10,9,8], COOPERATIVE=[10,9,8])
        def hardened(obj):
            return replace_fields(obj, maxHP=fields(obj)['maxHP']*1.5)
        def mount_hp(mount):
            return {k:hardened(v) for k,v in fields(mount).items()
                    if k.startswith('HitLocation') and 'maxHP' in fields(v)}
        for engine in ('ABC1_Engine','ABC2_Engine'):
            part = fields(ship)[engine]
            updates[engine] = replace_fields(part, **mount_hp(part))
        aliases = {}
        for old_id, (new_id, alias) in HIEI_SHELLS.items():
            original = GameParams.dataByID[old_id]
            aliases[fields(original)['name']] = alias
            changes = hiei_shell(fields(original))
            # Keep native precomputation in the stock speed range. The server
            # transmits the actual shot vector and flight duration per shot.
            changes.pop('bulletSpeed', None)
            publish(alias, replace_fields(original, id=new_id, name=alias, index=alias[:7],
                                          **changes))
        for key in ('B1_356_45', 'C1_356_45'):
            main = fields(ship)[key]
            changes = {}
            for k, v in fields(main).items():
                if k.startswith('HP_JGM') and 'ammoList' in fields(v):
                    changes[k] = replace_fields(v, shotDelay=15., ammoList=tuple(aliases[x] for x in fields(v)['ammoList']),
                                               rotationSpeed=(4.,fields(v)['rotationSpeed'][1]),
                                               **mount_hp(v))
            updates[key] = replace_fields(main, sigmaCount=2.1, **changes)
        for hull in ('A_Hull_1941', 'B_Hull_1942'):
            body = fields(ship)[hull]
            parts = {k:hardened(v) for k,v in fields(body).items() if k=='SG' or k.startswith('Ammo_')}
            for section in ('Cit','Hull','Bow','St','SS','Cas','SSC'):
                parts[section] = replace_fields(fields(body)[section], regeneratedHPPart=.5 if section=='Cit' else .75)
            updates[hull] = replace_fields(body, maxSpeed=35., health=float(KONGO_HP),
                                          floodParams=(.333*.55,)+tuple(fields(body)['floodParams'][1:]),
                                          armor=hiei_plates(fields(body)['armor']), **parts)
        guns = fields(ship)['BC_ATBA']
        mounts = {k: replace_fields(v, shotDelay=fields(v)['shotDelay']*.6, idealRadius=fields(v)['idealRadius']*.5,
                                   **mount_hp(v))
                  for k,v in fields(guns).items() if k.startswith('HP_JGS') and 'shotDelay' in fields(v)}
        updates['BC_ATBA'] = replace_fields(guns, maxDist=7000., **mounts)
        # Distribute each boosted North Carolina aura over Hiei's own guns.
        for group, zone, (distance, strength, _) in zip(
                ('BC_ATBA','C_AirDefense','C_AirDefense'), ('AuraFar','AuraMedium','AuraNear'), HIEI_AA):
            bank = updates.get(group, fields(ship)[group])
            names = fields(fields(bank)[zone])['guns']
            changes = {}
            for key in names:
                changes[key] = replace_fields(fields(bank)[key], antiAirAuraDistance=distance,
                                             antiAirAuraStrength=strength/len(names))
            updates[group] = replace_fields(bank, **changes)
        new_ship = replace_fields(ship, **updates)
        GameParams.data[name] = GameParams.dataByID[fields(ship)['id']] = new_ship
        for key, item in GameParams.data.items():
            attrs = fields(item)
            if attrs.get('index') in _balance_items and name not in attrs['excludes']:
                updated = replace_fields(item, excludes=list(attrs['excludes'])+[name])
                publish(key, updated)
                _balance_previous[id(updated)] = updated
    if 'PJW416_Maya' not in GameParams.data:
        template = GameParams.data['PJW015_Takao']
        personality = fields(template)['CrewPersonality']
        allowed = fields(personality)['ships']
        permissions = replace_fields(allowed,ships=[ARP_CRUISERS[MAYA]])
        person = replace_fields(personality,personName='Maya',ships=permissions)
        commander = replace_fields(template,name='PJW416_Maya',index='PJW416',id=3857884880,
                                   CrewPersonality=person)
        publish('PJW416_Maya',commander)
        _balance_previous[id(commander)] = commander
    yamato = 'PJSB700_ARP_Yamato'
    if yamato not in GameParams.data:
        base = GameParams.data['PJSB018_Yamato_1944']
        upgrades = replace_fields(fields(base)['ShipUpgradeInfo'],costCR=0,costGold=28000,costXP=0)
        # Use a private visual hull while retaining 1219756 armor and gameplay modules.
        hull = replace_fields(fields(base)['A_Hull'],
            model='content/gameplay/japan/ship/battleship/JSB015_Yamato_ARP2020/JSB015_Yamato_ARP2020.model')
        def arp_guns(section, mounts, model):
            guns = fields(base)[section]
            return replace_fields(guns, **{key:replace_fields(fields(guns)[key],
                model='content/gameplay/xi/'+model+'.model') for key in mounts})
        main = arp_guns('A_Artillery', ('HP_JGM_1','HP_JGM_2','HP_JGM_3'), 'JGM775_460mm_45_Type94_ARP2020')
        secondary = arp_guns('A_ATBA', ('HP_JGS_1','HP_JGS_2'), 'JGS776_155mm60_Type3_ARP2020')
        hull = replace_fields(hull,**{k:replace_fields(fields(hull)[k],regeneratedHPPart=1.)
                                     for k in ('Hull','Bow','Cas','St','SS','Cit')})
        hull = replace_fields(hull,armor=yamato_plates(fields(hull)['armor']),
            maxSpeed=34.,health=float(YAMATO_HP),floodParams=(.333*.15,)+tuple(fields(hull)['floodParams'][1:]))
        secondary = replace_fields(secondary, **{k:replace_fields(v,
            model='content/gameplay/arp700/'+fields(v)['model'].split('/')[-1])
            for k,v in fields(secondary).items() if k.startswith('HP_JGS_') and fields(v).get('index') in ('PJGS009','PJGS139')})
        aliases = {}
        for old_id,(new_id,alias) in YAMATO_SHELLS.items():
            original = GameParams.dataByID[old_id]
            aliases[fields(original)['name']] = alias
            spec = yamato_shell(fields(original))
            color = 'blue' if fields(original)['ammoType']=='AP' else 'red'
            spec.update(ownTracerTexture='particles/trails/Trail_PMK_Torpedobeat_APR19_'+color+'.tga',
                        tracerLength=145.,tracerThickness=.11)
            if fields(original)['ammoType']=='AP':
                spec.pop('bulletSpeed',None)
            publish(alias,replace_fields(original,id=new_id,name=alias,index=alias[:7],**spec))
        mounts = {}
        for k,v in fields(main).items():
            if k.startswith('HP_JGM_'):
                mounts[k] = replace_fields(v,shotDelay=25.,
                    armor={key:mm+150. if mm>0 else mm for key,mm in fields(v)['armor'].items()},rotationSpeed=(4.,fields(v)['rotationSpeed'][1]),
                    ammoList=tuple(aliases[n] for n in fields(v)['ammoList']))
        main = replace_fields(main,sigmaCount=2.3,**mounts)
        secondary_ammo = {}
        for old_id,(new_id,alias,pen,speed) in YAMATO_SECONDARY.items():
            original = GameParams.dataByID[old_id]
            secondary_ammo[fields(original)['name']] = (alias, bool(speed))
            publish(alias,replace_fields(original,id=new_id,name=alias,index=alias[:7],
                    alphaPiercingHE=pen,bulletSpeed=speed or fields(original)['bulletSpeed']))
        def tune_yamato_bank(bank, atba):
            # 1219756 exposes a single range and sigma for the entire ATBA bank.
            edits = dict(maxDist=14246.,sigmaCount=2.1) if atba else {}
            for key,part in fields(bank).items():
                values = fields(part)
                if key.startswith('Aura') and 'shotDelay' in values:
                    edits[key] = replace_fields(part,shotDelay=values['shotDelay']*.7)
                if not key.startswith('HP_'):
                    continue
                tweak = {}
                if atba and 'ammoList' in values:
                    alias,large = secondary_ammo[values['ammoList'][0]]
                    tweak.update(ammoList=(alias,),shotDelay=3. if large else values['shotDelay']*.7,
                                 idealRadius=values['idealRadius']*(.2 if large else .4))
                for attr,scale in (('antiAirAuraDistance',1.3),('antiAirAuraStrength',1.4)):
                    if attr in values:
                        tweak[attr] = values[attr]*scale
                if tweak:
                    edits[key] = replace_fields(part,**tweak)
            return replace_fields(bank,**edits)
        secondary = tune_yamato_bank(secondary, True)
        air = tune_yamato_bank(fields(base)['A_AirDefense'], False)
        abilities = fields(GameParams.data['PJSB708_Hiei_Arpeggio'])['ShipAbilities']
        slots_y = {}
        for slot, changes in [('AbilitySlot1',dict(reloadTime=60.,workTime=30.)),('AbilitySlot3',dict(workTime=30.))]:
            original = fields(abilities)[slot]
            variants = []
            for key,mode in fields(original)['abils']:
                item = GameParams.data[key]
                flavor=replace_fields(fields(item)[mode],**changes)
                if slot=='AbilitySlot1':
                    key=FULL_NAMES[len(variants)]
                    publish(key,replace_fields(item,name=key,index=key[:6],id=FULL_REPAIRS[len(variants)],
                                               Default=flavor,Yamato=flavor))
                else:
                    publish(key,replace_fields(item,Yamato=flavor))
                variants.append((key,'Yamato'))
            slots_y[slot] = replace_fields(original,abils=variants)
        publish(yamato,replace_fields(base,index='PJSB700',name=yamato,id=3560912592,A_Hull=hull,
            ShipAbilities=replace_fields(abilities,**slots_y),
            A_Artillery=main,A_ATBA=secondary,A_AirDefense=air,
            group='special',ShipUpgradeInfo=upgrades,permoflages=['PCEP120_Permo_Upgr_10_lvl']))
    if 'PJW418_Yamato' not in GameParams.data:
        template = GameParams.data['PJW015_Takao']
        personality = fields(template)['CrewPersonality']
        permissions = replace_fields(fields(personality)['ships'],ships=[yamato])
        person = replace_fields(personality,personName='Yamato',ships=permissions)
        commander = replace_fields(template,name='PJW418_Yamato',index='PJW418',id=3855787728,
                                   CrewPersonality=person)
        publish('PJW418_Yamato',commander)
        _balance_previous[id(commander)] = commander
    if MUSASHI_NAME not in GameParams.data:
        base = GameParams.data[yamato]
        hull = replace_fields(fields(base)['A_Hull'],
            model='content/gameplay/japan/ship/battleship/JSB016_Musashi_ARP2020/JSB016_Musashi_ARP2020.model')
        main = arp_guns('A_Artillery',('HP_JGM_1','HP_JGM_2','HP_JGM_3'),'JGM777_460mm45_Type96_ARP2020')
        secondary = arp_guns('A_ATBA',('HP_JGS_1','HP_JGS_2'),'JGS778_155mm60_Type3_ARP2020')
        replacements={}
        for old,(ident,key,source,velocity) in MUSASHI_SECONDARY.items():
            shell=GameParams.dataByID[source]
            publish(key,replace_fields(shell,id=ident,name=key,index=key[:7],bulletSpeed=velocity))
            replacements[YAMATO_SECONDARY[old][1]]=key
        secondary=replace_fields(secondary,**{
            hp:replace_fields(mount,ammoList=tuple(replacements[k] for k in fields(mount)['ammoList']))
            for hp,mount in fields(secondary).items() if hp.startswith('HP_') and 'ammoList' in fields(mount)})
        publish(MUSASHI_NAME,replace_fields(base,index='PJSB701',name=MUSASHI_NAME,id=MUSASHI,
                                           A_Hull=hull,A_Artillery=main,A_ATBA=secondary))
        template = GameParams.data['PJW418_Yamato']
        person = fields(template)['CrewPersonality']
        allowed = replace_fields(fields(person)['ships'],ships=[MUSASHI_NAME])
        person = replace_fields(person,personName='Musashi',ships=allowed)
        commander = replace_fields(template,name='PJW417_Musashi',index='PJW417',id=MUSASHI_CAPTAIN,
                                   CrewPersonality=person)
        publish('PJW417_Musashi',commander)
        _balance_previous[id(commander)] = commander
    for ident, bonuses in CAPTAIN_BONUSES.items():
        cap = GameParams.dataByID[ident]
        if fields(cap).get('_arpSpecialized'):
            continue
        skills = fields(cap)['Skills']
        adjusted = {}
        for label, row in fields(skills).items():
            bonus = bonuses.get(fields(row).get('skillType'))
            if bonus:
                adjusted[label] = replace_fields(row,**bonus)
        cap = replace_fields(cap,Skills=replace_fields(skills,**adjusted),_arpSpecialized=True)
        publish(fields(cap)['name'],cap)
        _balance_previous[id(cap)] = cap
    for sid, cruiser_name in ARP_CRUISERS.items():
        vessel = GameParams.data[cruiser_name]
        if fields(vessel).get('_arpCruiserTuned'):
            continue
        maya = sid==MAYA
        aliases = {}
        for item,(ident,alias) in ARP_AMMO[sid].items():
            original = GameParams.dataByID[item]
            aliases[fields(original)['name']] = alias
            tuning = cruiser_shell(sid,item,fields(original))
            if item==ARP_AP:
                tuning.pop('bulletSpeed',None)
            publish(alias,replace_fields(original,id=ident,name=alias,index=alias[:7],**tuning))
        if not maya:
            torp = GameParams.dataByID[ARP_AMMO[TAKAO][ARP_TORP][0]]
            alias = 'PJPT133_Takao_Stealth'
            publish(alias,replace_fields(torp,id=STEALTH_TORP,index=alias[:7],name=alias,
                                         visibilityFactor=.8,alphaDamage=62455.))
        updates = dict(_arpCruiserTuned=True)
        updates.update(level=9,battleLevels=replace_fields(fields(vessel)['battleLevels'],
                           PVP=[10,9,8,7],COOPERATIVE=[10,9,8,7]))
        body = fields(vessel)['HullDefault']
        parts = {k:replace_fields(fields(body)[k],regeneratedHPPart=.5 if k=='Cit' else .75)
                 for k in ('Hull','Bow','Cas','St','SS','Cit')}
        updates['HullDefault'] = replace_fields(body,health=float(CRUISER_HP),maxSpeed=42.,
            floodParams=(.333*.4,)+tuple(fields(body)['floodParams'][1:]),rudderTime=fields(body)['rudderTime']*.8,
                                               armor=cruiser_plates(fields(body)['armor'],sid),**parts)
        for bank in ('ArtilleryDefault','TorpedoesDefault','ATBADefault','AirDefenseDefault'):
            group = fields(vessel)[bank]
            changes = {}
            if bank=='ArtilleryDefault':
                changes['maxDist'] = fields(group)['maxDist']+3000.
            if maya and bank=='ATBADefault':
                changes.update(maxDist=fields(group)['maxDist']*1.4,sigmaCount=fields(group)['sigmaCount']*1.75)
            for key,mount in fields(group).items():
                if not key.startswith('HP_'):
                    continue
                values = fields(mount)
                edit = {}
                if 'antiAirAuraStrength' in values:
                    edit['antiAirAuraStrength'] = values['antiAirAuraStrength']*ARP_AA[sid]
                    if maya and 'antiAirAuraDistance' in values:
                        edit['antiAirAuraDistance'] = values['antiAirAuraDistance']*MAYA_AA_RANGE
                if 'ammoList' in values:
                    edit['ammoList'] = tuple(aliases.get(x,x) for x in values['ammoList'])
                    if bank=='ArtilleryDefault':
                        edit['shotDelay'] = 7.2 if maya else 10.5
                        if 'armor' in values:
                            edit['armor'] = {k:320. if mm>0 else mm for k,mm in values['armor'].items()}
                    elif bank=='TorpedoesDefault' and not maya:
                        edit['shotDelay'] = values['shotDelay']*.65
                    elif bank=='ATBADefault' and maya:
                        edit.update(shotDelay=values['shotDelay']*.5,idealRadius=values['idealRadius']*.5)
                if edit:
                    changes[key] = replace_fields(mount,**edit)
            updates[bank] = replace_fields(group,**changes)
        abilities = fields(vessel)['ShipAbilities']
        slot = fields(abilities)['AbilitySlot3']
        repairs = [(HIEI_ABILITIES[i][1],'Hiei') for i in (REBUILD,REBUILD_PREMIUM)]
        control = fields(abilities)['AbilitySlot0']
        choices = []
        for key,variant in fields(control)['abils']:
            if key=='PCY001_CrashCrew':
                source = GameParams.data[key]
                flavor = replace_fields(fields(source)[variant],reloadTime=60.)
                publish(key,replace_fields(source,ArpCruiser=flavor))
                variant = 'ArpCruiser'
            choices.append((key,variant))
        control = replace_fields(control,abils=choices)
        defense = fields(abilities)['AbilitySlot1']
        if maya:
            choices = [(HIEI_ABILITIES[MAYA_DEFENSE][1],'Default') if key=='PCY003_AirDefenseDisp'
                       else (key,variant) for key,variant in fields(defense)['abils']]
            defense = replace_fields(defense,abils=choices)
        updates['ShipAbilities'] = replace_fields(abilities,AbilitySlot0=control,AbilitySlot1=defense,
            AbilitySlot2=replace_fields(fields(abilities)['AbilitySlot2'],abils=[(HIEI_ABILITIES[HIEI_RADAR][1],'Hiei')]),
            AbilitySlot3=replace_fields(slot,abils=repairs),
            AbilitySlot4=replace_fields(fields(abilities)['AbilitySlot4'],abils=[(KLEIN_NAME,'H2018_PVP')]))
        publish(cruiser_name,replace_fields(vessel,**updates))
    reference = fields(GameParams.data['PJSB708_Hiei_Arpeggio'])
    for sid,key in KONGO.items():
        changes = {k:reference[k] for k in ('level','battleLevels','ShipAbilities','ABC1_Engine',
                   'ABC2_Engine','B1_356_45','C1_356_45','A_Hull_1941','B_Hull_1942','BC_ATBA',
                   'B_AirDefense','C_AirDefense')}
        if sid==3555669712:
            slots = changes['ShipAbilities']
            eclipse = GameParams.data['PXY006_CrashAll']
            mode = replace_fields(fields(eclipse)['Default'],workTime=20.)
            publish('PXY006_CrashAll',replace_fields(eclipse,Kongou=mode))
            fifth = replace_fields(fields(slots)['AbilitySlot4'],abils=[('PXY006_CrashAll','Kongou')])
            changes['ShipAbilities'] = replace_fields(slots,AbilitySlot4=fifth)
        elif sid==HARUNA:
            slots = changes['ShipAbilities']
            event = GameParams.data['PXY006_CrashAll']
            mode = replace_fields(fields(event)['Default'],**FIELD)
            publish(FIELD_NAME,replace_fields(event,id=FIELD_ID,index=FIELD_NAME[:6],name=FIELD_NAME,Default=mode))
            fifth = replace_fields(fields(slots)['AbilitySlot4'],abils=[(FIELD_NAME,'Default')])
            changes['ShipAbilities'] = replace_fields(slots,AbilitySlot4=fifth)
        changes['ShipUpgradeInfo'] = replace_fields(fields(GameParams.data[key])['ShipUpgradeInfo'],costGold=kongo_gold(sid))
        publish(key,replace_fields(GameParams.data[key],**changes))
    for ident in KONGO_CREWS:
        cap = GameParams.dataByID[ident]
        cap = replace_fields(cap,Skills=fields(GameParams.data['PJW010_Hiei'])['Skills'])
        publish(fields(cap)['name'],cap)
        _balance_previous[id(cap)] = cap
    for key,item in list(GameParams.data.items()):
        attrs = fields(item)
        if attrs.get('index') in _balance_items and not set(KONGO.values()).issubset(attrs['excludes']):
            updated = replace_fields(item,excludes=sorted(set(attrs['excludes']).union(KONGO.values())))
            publish(key,updated)
            _balance_previous[id(updated)] = updated
    takao = GameParams.dataByID[TAKAO]
    if RED_NAME not in GameParams.data:
        models = dict(fields(takao)['peculiarityModels'])
        for original,blue in list(models.items()):
            if '/ship/cruiser/' in original:
                models[original] = models[blue] = 'content/gameplay/japan/ship/cruiser/JSC508_Takao_1944_Red_Arpeggio/JSC508_Takao_1944_Red_Arpeggio.model'
            elif '/gun/main/' in original:
                gun = 'JGM657_203mm50_Type_E_RF' if '_RF' in original else 'JGM658_203mm50_Type_C_mod'
                suffix = '_dead.model' if original.endswith('_dead.model') else '.model'
                models[original] = models[blue] = 'content/gameplay/xi/'+gun+'_Red_Arpeggio'+suffix
        skin = replace_fields(GameParams.data['PJES508_HSF_Harekaze'],id=RED_TAKAO,name=RED_NAME,
            index='PJES478',peculiarity='arpeggio',peculiarityModels=models,nodesConfig={},costGold=0,
            visibilityFactor=1.,shootShift=1.,afterBattleRepair=1.,freeExpFactor=1.,expFactor=1.,peculiarityFlag='')
        publish(RED_NAME,skin)
        publish(ARP_CRUISERS[TAKAO],replace_fields(takao,canEquipCamouflage=True,permoflages=[RED_NAME]))
    for sid,key in MYOKO.items():
        vessel = GameParams.data[key]
        if fields(vessel).get('_myokoTuned'):
            continue
        aliases = {fields(GameParams.dataByID[i])['name']:ARP_AMMO[TAKAO][i][1] for i in (ARP_HE,ARP_AP)}
        for item,(ident,alias) in MYOKO_AMMO[sid].items():
            base = GameParams.dataByID[item] if item==ARP_TORP else GameParams.dataByID[ARP_AMMO[TAKAO][item][0]]
            publish(alias,replace_fields(base,id=ident,name=alias,index=alias[:7],**myoko_projectile(sid,item)))
            aliases[fields(GameParams.dataByID[item])['name']]=alias
        changes = dict(level=8,battleLevels=reference['battleLevels'],_myokoTuned=True,
                       ShipUpgradeInfo=replace_fields(fields(vessel)['ShipUpgradeInfo'],costGold=35000),
                       ShipAbilities=fields(takao)['ShipAbilities'])
        for bank,part in fields(vessel).items():
            if bank in ('A_Hull','B_Hull','C_Hull'):
                body = fields(part)
                sections = {k:replace_fields(body[k],regeneratedHPPart=.5 if k=='Cit' else .75)
                            for k in ('Hull','Bow','Cas','St','SS','Cit')}
                changes[bank] = replace_fields(part,health=float(MYOKO_HP),maxSpeed=38.,rudderTime=body['rudderTime']*.8,
                    floodParams=(.333*(1.-MYOKO_BELT),)+tuple(body['floodParams'][1:]),armor=myoko_plates(body['armor'],sid),**sections)
            elif bank.endswith('_Torpedoes'):
                edits={}
                for hp,mount in fields(part).items():
                    if not hp.startswith('HP_') or 'ammoList' not in fields(mount):
                        continue
                    values=fields(mount)
                    edit=dict(deadZone=forward_dead_zone(values['deadZone']))
                    if sid in MYOKO_TUBES:
                        edit.update(shotDelay=MYOKO_TUBES[sid][0],ammoList=(MYOKO_AMMO[sid][ARP_TORP][1],))
                    edits[hp]=replace_fields(mount,**edit)
                changes[bank]=replace_fields(part,**edits)
            elif bank=='ArtilleryDefault' or bank.endswith('_AirDefense'):
                edits = {}
                if bank=='ArtilleryDefault':
                    edits['maxDist'] = fields(part)['maxDist']+3000.
                for hp,mount in fields(part).items():
                    if not hp.startswith('HP_'):
                        continue
                    values = fields(mount)
                    edit = {}
                    if 'antiAirAuraStrength' in values:
                        edit['antiAirAuraStrength'] = values['antiAirAuraStrength']*ARP_AA[TAKAO]
                    if 'ammoList' in values and bank=='ArtilleryDefault':
                        edit.update(shotDelay=16.2 if sid==MYOKO_LEAD else 12.,
                                    ammoList=tuple(aliases.get(x,x) for x in values['ammoList']))
                        if sid==MYOKO_LEAD:
                            edit['idealRadius']=values['idealRadius']*.95
                        if 'armor' in values:
                            edit['armor'] = {k:(295. if sid==MYOKO_LEAD else 275.) if v>0 else v for k,v in values['armor'].items()}
                    if edit:
                        edits[hp] = replace_fields(mount,**edit)
                changes[bank] = replace_fields(part,**edits)
        publish(key,replace_fields(vessel,**changes))
    for ident, (name, _, template, _, _) in ARP_MODS.iteritems():
        if name in GameParams.data and GameParams.dataByID.get(ident) is GameParams.data[name]:
            continue
        if name in GameParams.data or ident in GameParams.dataByID:
            raise ValueError('Conflicting Hiei upgrade')
        item = GPData()
        item.__dict__.update(_balance_modernization(ident, fields(GameParams.data[template])))
        GameParams.data[name] = GameParams.dataByID[ident] = item
    xi_names = {fields(obj)['index']:fields(obj)['name'] for obj in GameParams.data.itervalues()
                if fields(obj).get('offlineSupership')}
    for ident,(name,slot,template,price,effects,codes) in list(XI_MODS.items())+list(UNIQUE_MODS.items()):
        if ident in UNIQUE_MODS:
            owners = [k for k in codes if k in GameParams.data]
        else:
            owners = [xi_names[k] for k in codes if k in xi_names]
        if owners and name not in GameParams.data:
            item = GPData()
            item.__dict__.update(_balance_modernization(ident,fields(GameParams.data[template]),owners))
            publish(name,item)
    # Only dedicated visual aliases are changed. Ordinary ships share stock ammunition.
    for source,(ident,key) in ARP_TRACER_ALIASES.items():
        publish(key,replace_fields(GameParams.dataByID[source],name=key,index=key[:7],id=ident))
    tracers = list(HIEI_SHELLS.values())+list(YAMATO_SHELLS.values())
    tracers += list(ARP_TRACER_ALIASES.values())+list(YAMATO_SECONDARY.values())+list(MUSASHI_SECONDARY.values())
    for ammo in list(ARP_AMMO.values())+list(MYOKO_AMMO.values()):
        tracers.extend(pair for source,pair in ammo.items() if source!=ARP_TORP)
    for record in tracers:
        ident,key = record[:2]
        original = GameParams.dataByID[ident]
        color = 'blue' if fields(original)['ammoType']=='AP' else 'red'
        path = 'particles/trails/Trail_PMK_Torpedobeat_APR19_'+color+'.tga'
        # Keep commander overrides and standard smoke identical on ARP-only shells.
        smoke = 'particles/trails/Trail_smoke_commander_'+('B' if color=='blue' else 'R')+'.tga'
        publish(key,replace_fields(original,ownTracerTexture=path,tracerTexture=path,
                                   tracerLength=145.,tracerThickness=.11,
                                   smokeTexture=smoke,crewSmokeTexture=smoke,
                                   smokeThickness=.38,smokeOpacity=.95,smokeAlphaFalloff=110.))
    effect = 'sfx/GroundExploTorpedo_Arpeggio.xml'
    key = 'PJPA915_ARP_Torpedo_FX'
    publish(key,replace_fields(GameParams.dataByID[4276077264],name=key,index='PJPA915',
                               id=ARP_TORPEDO_FX,water=effect,ground=effect,projDestroyedEffect=effect))
    # Native premium purchases debit the same gold as the web shop. Do this
    # after cloning so editions sharing a source hull keep their own prices.
    for vessel in premiums:
        values = fields(vessel)
        species = {'B':'Battleship', 'C':'Cruiser', 'D':'Destroyer'}[values['index'][3]]
        gold = premium_gold(values['level'], species)
        info = replace_fields(values['ShipUpgradeInfo'], costGold=gold)
        publish(values['name'], replace_fields(vessel, ShipUpgradeInfo=info))
    # Apply prices after cloning variants, then copy changed ancestors so
    # a shared hull never gives an ARP edition its parent's research route.
    import ResMgr, json
    # Patch numeric fields on independent copies, after ARP derivatives
    # have been cloned. Do not modify IDs, component membership or models.
    section = ResMgr.openSection('content/import-display.json')
    if section is not None:
        def apply_numeric(obj, edits):
            attrs = fields(obj)
            changes = {}
            for label, val in edits.iteritems():
                label = label.encode('ascii')
                if label not in attrs:
                    continue
                old = attrs[label]
                if isinstance(val, dict):
                    changes[label] = apply_numeric(old, val)
                elif isinstance(val, (int, long, float)) and isinstance(old, (int, long, float)):
                    changes[label] = val
                elif isinstance(val, list) and isinstance(old, (list, tuple)) and len(val)==len(old):
                    changes[label] = type(old)(val)
            return replace_fields(obj, **changes) if changes else obj
        for ident, patch in json.loads(section.asBinary).iteritems():
            target = GameParams.dataByID.get(int(ident))
            label = fields(target).get('name')
            if label and label == patch['name'] and int(ident) not in ARP_VISUAL_SHIPS:
                publish(label, apply_numeric(target, patch['edits']))
    section = ResMgr.openSection('content/import-armor.json')
    if section is not None:
        for ident, patch in json.loads(section.asBinary).iteritems():
            target = GameParams.dataByID.get(int(ident))
            attrs = fields(target)
            if int(ident) in ARP_VISUAL_SHIPS or attrs.get('name') != patch['name']:
                continue
            changes = {}
            for ref, view in patch['hulls'].iteritems():
                ref = ref.encode('ascii')
                original = attrs.get(ref)
                if fields(original).get('model') == view['model']:
                    plates = {int(k): float(v) for k, v in view['plates'].iteritems()}
                    changes[ref] = replace_fields(original, armor=plates)
            if changes:
                publish(attrs['name'], replace_fields(target, **changes))
    section = ResMgr.openSection('content/native-research.json')
    plan = json.loads(section.asBinary) if section is not None else {}
    links = []
    for key,route in plan.iteritems():
        vessel = GameParams.dataByID[int(key)]
        if fields(vessel)['name']!=route['name']:
            raise ValueError('Unexpected native research ID')
        info = replace_fields(fields(vessel)['ShipUpgradeInfo'],costGold=0,costSaleGold=0,
                              costXP=route['xp'],costCR=route['credits'])
        group = 'upgradeable' if route['parent'] else 'start'
        publish(fields(vessel)['name'],replace_fields(vessel,group=group,ShipUpgradeInfo=info,
                                                       offlineResearchID=int(key)))
        if route['parent']:
            links.append((route['parent'],route['source'].encode('ascii'),int(key)))
    if not plan:
        links = [(pid,fields(GameParams.dataByID[mid])['name'],sid)
                 for pid,mid,sid in NATIVE_XI_LINKS if sid in GameParams.dataByID]
    for parent_id, hull_name, child_id in links:
        child = GameParams.dataByID.get(child_id)
        if child is None:
            continue
        parent = GameParams.dataByID[parent_id]
        tree = fields(parent)['ShipUpgradeInfo']
        hull = fields(tree)[hull_name]
        targets = list(fields(hull)['nextShips'])
        child_name = fields(child)['name']
        if child_name not in targets:
            targets.append(child_name)
            updated = replace_fields(tree, **{hull_name: replace_fields(hull, nextShips=targets)})
            publish(fields(parent)['name'], replace_fields(parent, ShipUpgradeInfo=updated))
    _publish_refits(fields, replace_fields, publish)
    return result

load = _balance_load
"""


DIVE_HOOK = """
_dive_original_load = load
_dive_previous = {}

def _dive_load(*args, **kwargs):
    result = _dive_original_load(*args, **kwargs)
    current = {}
    def fields(obj):
        return obj if isinstance(obj, dict) else getattr(obj, '__dict__', {})
    for plane in GameParams.data.itervalues():
        row = fields(plane)
        if ('bombSalvoCoefGround' not in row or not row.get('bombName') or
                not row.get('bombSalvoCoefDefense') or not row.get('bombSalvoCoef')):
            continue
        if fields(row.get('typeinfo')).get('species', 'Dive') != 'Dive':
            continue
        outer = fields(GameParams.data.get(row.get('bombName'))).get('outterSalvoSize')
        if not outer or len(outer) != 2 or min(outer) <= 0:
            continue
        current[id(plane)] = plane
        if id(plane) in _dive_previous:
            continue
        def axes(key):
            return [size * coef for size, coef in zip(outer, row[key])]
        normal = axes('bombSalvoCoef')
        wide = axes('bombSalvoCoefDefense')
        for manual, suffix in ((False, ''), (True, 'Ground')):
            for defense, sizes in (('', normal), ('Defense', wide)):
                key = 'bombSalvoCoef' + suffix + defense
                values = dive_axes(normal, sizes, manual)
                coefs = [value / size for value, size in zip(values, outer)]
                row[key] = tuple(coefs) if isinstance(row[key], tuple) else coefs
    _dive_previous.clear()
    _dive_previous.update(current)
    return result

load = _dive_load
"""


RESEARCH_PRICES = """
# The price list is keyed by numeric ID. ShipInfoSystem also asks for a
# price by name before login. Some imported names use a local model index
# which 1219756 converts to the wrong ID, leaving the XP deficit undefined.
_research_original_price = PriceList.getPrice
def _research_price(self, obj, currency):
    if isinstance(obj, basestring):
        ship = GameParams.data.get(obj)
        sid = getattr(ship, 'offlineResearchID', None)
        if sid is not None and ship.id == sid:
            obj = sid
    return _research_original_price(self, obj, currency)

PriceList.getPrice = _research_price
"""


def research_prices(raw):
    code = decode(raw)
    if code.co_filename == 'OfflineResearchPrices':
        code = marshal.loads(base64.b64decode(code.co_consts[2]))
    if not {'GameParams', 'PriceList', 'GlobalPriceList'}.issubset(code.co_names):
        raise ValueError('Expected the 1219756 price list')
    original = base64.b64encode(marshal.dumps(code))
    prefix = 'import marshal,base64\nexec marshal.loads(base64.b64decode(%r)) in globals()\n' % original
    return wrap(raw,compile(prefix+RESEARCH_PRICES,'OfflineResearchPrices','exec'))


def build(source, dest, manifest, install_carrier=False):
    """Stage the overlay and matching installation record together."""
    with open(manifest, 'rb') as stream:
        record = json.load(stream)
    with open(source, 'rb') as stream:
        if hashlib.sha256(stream.read()).hexdigest()!=record['sha256']:
            raise ValueError('Source does not match installation record')
    if os.path.exists(dest+'.json'):
        raise ValueError('Use a fresh manifest staging path')
    if os.path.exists(dest):
        raise ValueError('Use a fresh staging path')
    module = os.path.join(os.path.dirname(__file__), '..', 'server', 'arena_balance.py')
    with open(module,'rb') as f:
        rules = f.read().replace('\r\n','\n')
    for part in (os.path.join(os.path.dirname(module),'refit_plans.py'),
                 os.path.join(os.path.dirname(__file__),'native_refits.py')):
        with open(part,'rb') as f:
            rules += '\n'+f.read().replace('\r\n','\n')+'\n'
    rules += "\n_balance_items = set('PCM%03d'%i for i in range(1,63))\n"
    name = 'scripts/GameParams.pyc'
    if name not in record['modules']:
        raise ValueError('Missing supplemental ship loader')
    with zipfile.ZipFile(source) as src:
        raw = src.read(name)
        code = decode(raw)
        carrier = ''
        if code.co_filename=='OfflineSekiryu':
            code = marshal.loads(base64.b64decode(code.co_consts[2]))
            from native_sekiryu import PARAMS
            carrier = PARAMS
        if code.co_filename=='OfflineDiveReticle':
            code=marshal.loads(base64.b64decode(code.co_consts[2]))
        if install_carrier or '_sekiryu_load' in code.co_names:
            from native_sekiryu import PARAMS
            carrier = PARAMS
        # Rebuild from our embedded original, never stack two balance hooks.
        if code.co_filename=='OfflineFittingBalance' and '_balance_load' in code.co_names:
            code=marshal.loads(base64.b64decode(code.co_consts[2]))
        if '_offline_load' not in code.co_names or '_balance_load' in code.co_names:
            raise ValueError('Expected an unmodified offline GameParams loader')
        original = base64.b64encode(marshal.dumps(code))
        prefix = 'import marshal,base64\nexec marshal.loads(base64.b64decode(%r)) in globals()\n' % original
        updated = wrap(raw,compile(prefix+rules+HOOK+DIVE_HOOK+carrier, 'OfflineFittingBalance', 'exec'))
        changes = {name:updated}
        prices = 'scripts/CommonPrices.pyc'
        changes[prices] = research_prices(src.read(prices))
        if prices not in record['modules']:
            record['modules'].append(prices)
        if carrier:
            from native_sekiryu import slot_patch
            slots = 'scripts/m61dc8260.pyc'
            if slots not in record['modules']:
                raise ValueError('Missing XI slot module')
            changes[slots] = slot_patch(src.read(slots))
            if install_carrier:
                from native_sekiryu import avatar_patch
                avatar = 'scripts/Avatar.pyc'
                if avatar not in record['modules']:
                    raise ValueError('Missing native flight deck')
                changes[avatar] = avatar_patch(src.read(avatar))
        with zipfile.ZipFile(dest,'w') as out:
            for info in src.infolist():
                body = changes[info.filename] if info.filename in changes else src.read(info.filename)
                import copy
                out.writestr(copy.copy(info),body)
    with zipfile.ZipFile(dest) as out, zipfile.ZipFile(source) as src:
        if out.testzip() or out.namelist()!=src.namelist() or any(
                out.read(n)!=(changes[n] if n in changes else src.read(n)) for n in src.namelist()):
            raise ValueError('Unexpected client changes')


    with open(dest, 'rb') as stream:
        record['sha256'] = hashlib.sha256(stream.read()).hexdigest()
    with open(dest+'.json', 'wb') as stream:
        json.dump(record, stream, indent=2)


if __name__ == '__main__':
    build(*sys.argv[1:])
