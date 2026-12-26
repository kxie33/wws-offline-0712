"""Read one complete supplemental ship package for the client and server."""

import hashlib
import json
import os


ROOT = os.path.dirname(os.path.abspath(__file__))
BUILD = 1219756
CLIENT = os.path.join(ROOT, 'client', 'bin', str(BUILD), 'res_mods', '0.7.12.0')
SERVER_DATA = os.path.join(ROOT, 'data', 'ship-extensions.json')
CLIENT_DATA = os.path.join(CLIENT, 'content', 'offline_ships.json')
BATTLE_FIELDS = ('abilities', 'antiAir', 'armor', 'defenses', 'fires', 'floods',
                 'secondaries', 'ships', 'visibility')


def _read(path):
    with open(path, 'rb') as stream:
        return json.load(stream)


def _digest(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            digest.update(block)
    return digest.hexdigest()


def _asset(relative):
    path = os.path.realpath(os.path.join(CLIENT, *relative.split('/')))
    root = os.path.realpath(CLIENT) + os.sep
    if not relative.startswith('content/') or not os.path.normcase(path).startswith(os.path.normcase(root)):
        raise ValueError('Invalid supplemental client asset: ' + relative)
    return path


def is_gold_base(base):
    if base['group'] in ('special', 'specialUnsellable'):
        return True
    if base['group'] not in ('upgradeable', 'demoWithoutStats') or base['species'] == 'AirCarrier':
        return False
    modules = base['modules'].values()
    # The shop grants alternate modules in shared inventory. A surface ship
    # from the tech tree must have a fixed loadout to avoid unlocking upgrades.
    return not any(module['prev'] for module in modules) and len({module['type'] for module in modules}) == len(modules)


def _fixed_battle_units(entry, record, by_name, template):
    """Resolve a fully replaced, single-loadout surface ship's client units."""
    tree = record.get('$components', {}).get('ShipUpgradeInfo', {})
    if (entry['group'] != 'special' or not template or
            entry['species'] not in ('Cruiser', 'Battleship', 'Destroyer') or
            tree.get('$derive') != [template['name'], 'ShipUpgradeInfo']):
        return
    # Some imports retain the template's unit IDs in the server tables even
    # when the client drops that whole tree. Never guess across upgrade paths.
    inherited = {m['name'] for m in template['modules'].values()}
    if not inherited.issubset(tree.get('$drop', ())):
        return
    required = {'_Hull', '_Artillery', '_Engine', '_Suo'}
    modules = entry['modules']
    kinds = {m['type'] for m in modules.values()}
    if (len(kinds) != len(modules) or any(m['prev'] for m in modules.values()) or
            kinds not in (required, required | {'_Torpedoes'})):
        return
    units = {}
    for name, row in tree.get('$set', {}).items():
        unit = by_name.get(name)
        if not unit or unit['typeinfo']['type'] != 'Unit':
            continue
        if row['$set'].get('prev'):
            continue  # Only translate the original client stock IDs.
        species = unit['typeinfo']['species']
        if not species.endswith('Unit') or row['$set'].get('prev') != '':
            return
        kind = '_' + species[:-4]
        if kind in units:
            return
        units[kind] = unit['id']
    # A fixed import may replace its hull, guns and engine but retain a
    # separate torpedo unit. Preserve the complete client set in both cases.
    if set(units) in (required, kinds) and set(units.values()) != set(map(int, modules)):
        return units


def _fixed_hull(entry, record, by_name):
    """Read complete fixed hulls only. A partial template patch can inherit slots."""
    if (entry['group'] != 'special' or not record.get('$template') or
            entry['species'] not in ('Cruiser', 'Battleship', 'Destroyer')):
        return
    parts = record.get('$components', {})
    tree = parts.get('ShipUpgradeInfo', {}).get('$set', {})
    hulls = [row['$set']['components'] for key, row in tree.items()
             if by_name.get(key, {}).get('typeinfo', {}).get('species') == 'HullUnit'
             and 'components' in row.get('$set', {}) and not row['$set'].get('prev')]
    if len(hulls) != 1 or not hulls[0].get('artillery') or 'atba' not in hulls[0]:
        return
    # Alternative main batteries occupy the same slots, never both at once.
    if any(by_name.get(k,{}).get('typeinfo',{}).get('species')=='ArtilleryUnit'
           and v['$set'].get('prev') for k,v in tree.items()):
        return dict(hulls[0],artillery=hulls[0]['artillery'][:1])
    return hulls[0]


def _fixed_batteries(hull, parts):
    result = []
    for field in ('artillery', 'atba'):
        counts = []
        for ref in hull[field]:
            # Same hardpoint order as tools/arena_visual_slots.py.
            rows = parts.get(ref, {}).get('$set', {})
            mounts = [rows[k].get('$set', {}) for k in sorted(rows) if k.startswith('HP_')]
            if not mounts or any(not m.get('ammoList') or m.get('numBarrels') not in (1,2,3,4)
                                 for m in mounts):
                return
            counts.extend(int(m['numBarrels']) for m in mounts)
        result.append(tuple(counts))
    return result[0], result[1], None


def _carrier_batteries(record, banks):
    """Some single-hull RTS carriers remove individual inherited ATBA nodes."""
    if not record.get('$base') or len(banks) != 1:
        return
    edits = [v for key, v in record.get('$components', {}).items() if 'ATBA' in key]
    if len(edits) != 1 or any(k.startswith('HP_') for k in edits[0].get('$set', {})):
        return
    removed = {k for k in edits[0].get('$drop', ()) if k.startswith('HP_')}
    if not removed:
        return
    # These templates number mounts from 1 but enumerate them lexically (1,10,...,2).
    bank = next(iter(banks.values()))
    prefix = min(removed).rsplit('_', 1)[0]
    names = sorted('%s_%d' % (prefix, i+1) for i in range(len(bank)))
    if not removed.issubset(names):
        return
    kept = tuple(i for i, key in enumerate(names) if key not in removed)
    return (), tuple(int(bank[i]['barrels']) for i in kept), kept


def _fixed_air_slots(hull, parts):
    """Count client zones, including joint guns, without changing server damage zones."""
    if 'airDefense' not in hull or len(hull['artillery']) != 1:
        return
    count = 0
    inherit_main = False
    for field in ('artillery', 'atba', 'airDefense'):
        for ref in hull[field]:
            patch = parts.get(ref, {})
            if '$set' not in patch:
                return
            zones = sum(1 for row in patch['$set'].values()
                        if isinstance(row, dict) and 'isJoint' in row.get('$set', {}))
            count += zones
            if field == 'artillery':
                # A gun-only patch can still inherit the template's long-range aura.
                inherit_main = not zones and 'AuraFar' not in patch.get('$drop', ())
    return count, inherit_main


def air_target_count(ship):
    layout = BATTLE_AIR_SLOTS.get(ship['sid'])
    if layout is None:
        return len(ship['auras'])
    count, inherit_main = layout
    if inherit_main:
        count += len((ship.get('guns') or {}).get('auras', ()))
    return count


def fit_batteries(ship):
    """Bind visual slots on the fitted copy without changing the salvo budget."""
    layout = BATTLE_BATTERIES.get(ship['sid'])
    if layout is None:
        return ship
    main, secondary, kept = layout
    guns = ship['guns']
    if guns and main:
        guns['clientBarrels'] = main
        ship['systems']['guns'] = ship['systems']['guns'][:len(main)]
    fitted = ship['secondaries']
    if fitted and 'clientSlot' in fitted[0]:
        # These banks were resolved against this exact client hull, including
        # removed and inherited mounts. Do not apply the template a second time.
        return ship
    if not secondary:
        # An explicitly empty hull ATBA list has no valid firing point.
        ship['secondaries'] = []
        return ship
    guns = ship['secondaries']
    if not guns:
        return ship
    if kept is None:
        kept = range(min(len(guns), len(secondary)))
    slots = {index:slot for slot, index in enumerate(kept)}
    for i, gun in enumerate(guns):
        slot = slots.get(i)
        if slot is None:
            # Share a nearby visual on the same side where possible.
            x, z = gun['visualSlot'][:2]
            def proximity(j):
                a, b = guns[j]['visualSlot'][:2]
                return (x*a < 0, (a-x)**2 + (b-z)**2)
            slot = slots[min(kept, key=proximity)]
        gun.update(clientSlot=slot, clientBarrels=secondary)
    return ship


def validate(package, client_path=CLIENT_DATA, battle_units=None, batteries=None, air_slots=None):
    if package['schema'] != 1 or package['build'] != BUILD:
        raise ValueError('Incompatible supplemental ship package')
    if _digest(client_path) != package['clientSha256']:
        raise ValueError('Client and server supplemental ship packages differ')
    with open(os.path.join(ROOT, 'state', 'native-rts-controls-installed.json'), 'rb') as stream:
        override = json.load(stream)
    if ('scripts/GameParams.pyc' not in override['modules'] or
            _digest(os.path.join(CLIENT, 'scripts.zip')) != override['sha256']):
        raise ValueError('Supplemental GameParams loader is unavailable')
    client = _read(client_path)
    if client['schema'] != 1 or client['build'] != BUILD:
        raise ValueError('Incompatible supplemental client parameters')
    records = {str(row['id']): row for row in client['records'].values()}
    if len(records) != len(client['records']):
        raise ValueError('Duplicate supplemental parameter ID')
    ship_ids = {sid for sid, record in records.items() if record['typeinfo']['type'] == 'Ship'}
    if ship_ids != set(package['port']):
        raise ValueError('Client and server supplemental ship lists differ')
    commanders = package.get('azurCrews', {})
    crew_ids = {key for key, row in records.items() if row['typeinfo']['type'] == 'Crew'}
    if (len(crew_ids) != len(commanders) or
            crew_ids != {str(row['id']) for row in commanders.values()}):
        raise ValueError('Client and server commander lists differ')
    for sid, info in commanders.items():
        record = records[str(info['id'])]
        ship = package['port'].get(sid)
        if (not ship or ship['group'] != 'special' or ship['nation'] != record['typeinfo']['nation']
                or not info['person'].startswith('Azur_')
                or record['name'] != record['index'] + '_' + info['person']
                or record['$components']['CrewPersonality']['$set']['personName'] != info['person']):
            raise ValueError('Invalid bundled commander for ' + sid)
    stock = _read(os.path.join(ROOT, 'data', 'ships.json'))
    stock_names = {row['name']: sid for sid, row in stock.items()}
    stock_modules = {mid for row in stock.values() for mid in row['modules']}
    known_modules = set(stock_modules)
    known_modules.update(records)
    items = _read(os.path.join(ROOT, 'data', 'items.json'))
    new_items = package.get('items', {})
    if set(items).intersection(new_items) or not set(new_items).issubset(records):
        raise ValueError('Conflicting or missing client inventory data')
    if set(records).intersection(set(stock).union(stock_modules, items)) or set(client['records']).intersection(stock_names):
        raise ValueError('Supplemental client parameter ID is already registered')
    items.update(new_items)
    if any(items.get(sid, {}).get('kind') != 'Ship' for sid in ship_ids):
        raise ValueError('Missing supplemental ship in port inventory')
    battle = _read(os.path.join(ROOT, 'data', 'arena_battle.json'))
    shell_ids = set(battle['shells']).union(package['battle'].get('shells', {}))
    for table, additions in package['battle'].items():
        if set(battle[table]).intersection(additions):
            raise ValueError('Supplemental entries overwrite %s stock IDs' % table)
    legacy_air = _read(os.path.join(ROOT, 'data', 'arena_air.json'))
    if set(package['air']).intersection(legacy_air) or not set(package['air']).issubset(package['port']):
        raise ValueError('Conflicting supplemental carrier deck entries')
    all_ships = dict(stock)
    all_ships.update(package['port'])
    for sid, entry in package['port'].items():
        record = records[sid]
        if (record['index'], record['level'], record['typeinfo']['type']) != (entry['index'], entry['level'], 'Ship'):
            raise ValueError('Client and server ship identity differ: ' + sid)
        if record['typeinfo']['nation'] != entry['nation'] or record['typeinfo']['species'] != entry['species']:
            raise ValueError('Client and server ship class differ: ' + sid)
        group = entry['group']
        if record['group'] != group or group not in ('start', 'upgradeable', 'upgradeableExclusive', 'special'):
            raise ValueError('Expected a 1219756 port category: ' + sid)
        if not 1 <= entry['level'] <= 11:
            raise ValueError('Invalid supplemental ship tier: ' + sid)
        if sid in stock:
            raise ValueError('Supplemental port entry overwrites a stock ship: ' + sid)
        if group == 'special' and ((entry['level'] < 8 and not package['assets'].get(sid)) or not entry['permoflages'] or
                                  entry['costGold'] <= 0):
            raise ValueError('Invalid supplemental gold ship: ' + sid)
        if any(str(target) not in all_ships for module in entry['modules'].values() for target in module['nextShips']):
            raise ValueError('Unknown supplemental research destination: ' + sid)
        if any(mid not in known_modules for mid in entry['modules']):
            raise ValueError('Missing supplemental client module: ' + sid)
        if battle_units is not None:
            template = stock.get(stock_names.get(record.get('$template')))
            units = _fixed_battle_units(entry, record, client['records'], template)
            if units:
                battle_units[int(sid)] = units
        if batteries is not None or air_slots is not None:
            hull = _fixed_hull(entry, record, client['records'])
            parts = record.get('$components', {})
            if hull and air_slots is not None:
                slots = _fixed_air_slots(hull, parts)
                if slots is not None:
                    air_slots[int(sid)] = slots
            if batteries is not None:
                layout = None
                if hull:
                    layout = _fixed_batteries(hull, parts)
                elif entry['species'] == 'AirCarrier':
                    layout = _carrier_batteries(record, package['battle']['secondaries'].get(sid, {}))
                if layout is not None:
                    batteries[int(sid)] = layout
        if any(items.get(str(key), {}).get('kind') not in ('Camouflage', 'Permoflage', 'Skin')
               for key in entry['permoflages']):
            raise ValueError('Missing supplemental finish in port inventory: ' + sid)
        if entry['species'] == 'Submarine':
            raise ValueError('Missing 1219756 submarine battle controller: ' + sid)
        if entry['species'] == 'AirCarrier' and sid not in package['air']:
            raise ValueError('Missing 1219756 carrier deck configuration: ' + sid)
        if record.get('$base'):
            base_id = stock_names.get(record['$base'])
            base = stock.get(base_id)
            premium_carrier = (group == 'special' and entry['species'] == 'AirCarrier' and base and
                               base['group'] == 'special' and base['level'] == 7 and entry['level'] == 8)
            if (not base or (base['level'] != entry['level'] and not premium_carrier) or
                    base['nation'] != entry['nation'] or base['species'] != entry['species'] or
                    set(base['modules']) != set(entry['modules'])):
                raise ValueError('Incompatible historical ship model: ' + sid)
            if group == 'special' and not is_gold_base(base):
                raise ValueError('Incompatible original configuration for gold ship: ' + sid)
            if entry['species'] == 'AirCarrier' and package['air'][sid] != legacy_air.get(base_id):
                raise ValueError('Historical carriers must retain the original RTS deck: ' + sid)
            assets = package['assets'].get(sid, [])
        elif sid not in package['assets'] or not package['assets'][sid]:
            raise ValueError('Missing game assets for ' + sid)
        else:
            assets = package['assets'][sid]
            if not any(name.endswith('.model') for name in assets) or not any(name.endswith('.primitives') for name in assets):
                raise ValueError('Expected 1219756-format models and primitives for ' + sid)
        for name in assets:
            if not os.path.isfile(_asset(name)):
                raise ValueError('Missing supplemental client resource: ' + name)
        hulls = {mid for mid, module in entry['modules'].items() if module['type'] == '_Hull'}
        for table in (package['arena']['health'], package['arena']['motion']):
            if not hulls or not hulls.issubset(table.get(sid, {})):
                raise ValueError('Incomplete hull parameters for ' + sid)
        for field in BATTLE_FIELDS:
            if field == 'abilities':
                continue
            if entry['species']=='AirCarrier' and field=='ships' and sid not in package['battle'].get(field, {}):
                continue
            if not hulls.issubset(package['battle'][field].get(sid, {})):
                raise ValueError('Incomplete %s data for %s' % (field, sid))
        for hull in hulls:
            mesh = package['battle']['armor'][sid][hull]['mesh']
            if len(mesh) != 64 or any(char not in '0123456789abcdef' for char in mesh):
                raise ValueError('Invalid supplemental armor mesh: ' + mesh)
            if not os.path.isfile(os.path.join(ROOT, 'data', 'armor', mesh + '.armor')):
                raise ValueError('Missing supplemental armor mesh: ' + mesh)
            weapon_options = package['battle'].get('ships', {}).get(sid, {}).get(hull, {})
            for mid, weapon in weapon_options.items():
                if entry['modules'][mid]['type'] == '_Artillery' and any(str(a[0]) not in shell_ids for a in weapon['ammo']):
                    raise ValueError('Missing supplemental artillery shell for ' + sid)
    return package


BATTLE_UNITS = {}
BATTLE_BATTERIES = {}
# The two stock Hashidate targets omit playable artillery but retain its visual aura.
BATTLE_AIR_SLOTS = {3417224912:(3, False), 3416176336:(3, False)}
PACKAGE = validate(_read(SERVER_DATA), battle_units=BATTLE_UNITS,
                   batteries=BATTLE_BATTERIES, air_slots=BATTLE_AIR_SLOTS) if os.path.isfile(SERVER_DATA) else {}


def extend(catalog, section):
    """Add supplemental records bijectively and preserve stock IDs."""
    for table, records in PACKAGE.get(section, {}).items():
        if set(catalog[table]).intersection(records):
            raise ValueError('Supplemental entries overwrite %s stock IDs' % table)
        catalog[table].update(records)
