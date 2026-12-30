"""Fixed refits for the 1219756 client. Embedded by native_balance.py."""


def _publish_refits(fields, replace_fields, publish):
    registry = GameParams.dataByID
    if 4179572720 not in registry:
        return

    def stock(ship):
        return {fields(row)['ucType']:(label,row)
                for label,row in fields(fields(ship)['ShipUpgradeInfo']).items()
                if 'ucType' in fields(row) and not fields(row).get('prev')}

    def part(ship, field):
        kind = {'artillery':'_Artillery', 'torpedoes':'_Torpedoes'}.get(field, '_Hull')
        return fields(stock(ship)[kind][1])['components'][field][0]

    def mounts(bank):
        return sorted(k for k in fields(bank) if k.startswith('HP_'))

    def san_juan(ship, edits):
        replacements = {}
        for source,(ident,name) in SAN_JUAN_ROUNDS.items():
            original = registry[source]
            data = fields(original)
            publish(name, replace_fields(original, index=name[:7], id=ident,
                                         name=name, **san_juan_round(data)))
            replacements[data['name']] = name
        for field in ('artillery','torpedoes'):
            ref = part(ship, field)
            bank = fields(ship)[ref]
            changes = {}
            if field == 'artillery':
                changes['maxDist'] = fields(bank)['maxDist'] * SAN_JUAN_REACH
            for key in mounts(bank):
                mount = fields(bank)[key]
                row = fields(mount)
                ammo = tuple(replacements[k] for k in row['ammoList'])
                delay = row['shotDelay']
                if field == 'artillery':
                    delay /= SAN_JUAN_RATE
                changes[key] = replace_fields(mount, ammoList=ammo, shotDelay=delay)
            edits[ref] = replace_fields(bank, **changes)

    def exchange(ship, donor, field):
        ref = part(ship, field)
        original = fields(ship)[ref]
        source = fields(donor)[part(donor,field)]
        src = mounts(source)
        edits = {}
        # The deck owns the HP keys, masks, AA zones and firing limits.
        # The gun owns the model, ammunition, reload and turret animation.
        keep = ('position','horizSector','deadZone','pitchDeadZones','mainSector',
                'shootSector','antiAirAuraDistance','antiAirAuraStrength',
                'HitLocationArtillery','HitLocationTorpedo','miscFilter','miscFilterMode')
        for i,key in enumerate(mounts(original)):
            old = fields(fields(original)[key])
            if field=='atba' and old['numBarrels']!=2:
                continue
            mount = fields(source)[src[0 if field=='atba' else i % len(src)]]
            edits[key] = replace_fields(mount, **{k:old[k] for k in keep if k in old})
        for key in ('maxDist','sigmaCount','taperDist','normalDistribution'):
            if key in fields(source):
                edits[key] = fields(source)[key]
        return ref, replace_fields(original, **edits)

    for sid,plan in REFIT_PLANS.items():
        ship = registry[plan['base']]
        attrs = fields(ship)
        units = stock(ship)
        # A premium hull may not retain the parent's upgrade paths or XI child.
        original = fields(attrs['ShipUpgradeInfo'])
        tree = {k:v for k,v in original.items() if 'ucType' not in fields(v)}
        tree.update(costXP=0,costCR=0,costGold=refit_gold(plan),costSaleGold=0,lockedConfig=[])
        for kind,(label,row) in units.items():
            mid,code,name = refit_unit(plan,kind)
            unit = GameParams.data[label]
            publish(name,replace_fields(unit,index=code,id=mid,name=name,costCR=0,
                                        costXP=0,offlineResearchID=mid))
            components = dict(fields(row)['components'])
            if kind=='_Hull':
                for field in ('artillery','torpedoes'):
                    if components.get(field):
                        components[field] = [part(ship,field)]
            tree[name] = replace_fields(row,nextShips=[],prev='',components=components)
        info = GPData()
        info.__dict__.update(tree)
        slots = {}
        for dest,(source,slot,count) in plan['slots'].items():
            donor = fields(registry[source])['ShipAbilities']
            choices = fields(donor)['AbilitySlot%d'%slot]
            slots['AbilitySlot%d'%dest] = replace_fields(choices,slot=dest,
                                                        abils=fields(choices)['abils'][:count])
        edits = {}
        if plan['code'] == SAN_JUAN:
            san_juan(ship, edits)
        for key,field in (('main','artillery'),('secondary','atba'),('tubes','torpedoes')):
            if plan[key]:
                ref,bank = exchange(ship,registry[plan[key]],field)
                edits[ref] = bank
        if plan['speed']:
            ref = part(ship,'hull')
            edits[ref] = replace_fields(attrs[ref],maxSpeed=plan['speed'])
        publish(plan['name'],replace_fields(ship, name=plan['name'], index=plan['code'],
            id=sid,offlineResearchID=sid,group='special',ShipUpgradeInfo=info,
            isPaperShip=True,needShowProjectYear=False,
            ShipAbilities=replace_fields(attrs['ShipAbilities'],**slots),
            permoflages=attrs['permoflages'][:1],**edits))
