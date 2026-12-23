"""Load supplemental 1219756-format GameParams before the ship registry is built."""


PATCH = '''
_offline_original_load = load


def _offline_value(value):
    if isinstance(value, list):
        return [_offline_value(item) for item in value]
    if isinstance(value, unicode):
        return value.encode('utf-8')
    if not isinstance(value, dict):
        return value
    if set(value) == {'$tuple'}:
        return tuple(_offline_value(item) for item in value['$tuple'])
    if set(value) == {'$intmap'}:
        return {int(key): _offline_value(item) for key, item in value['$intmap'].items()}
    if set(value) == {'$gp'}:
        obj = GPData()
        obj.__dict__.update(_offline_value(value['$gp']))
        return obj
    return {_offline_value(key): _offline_value(item) for key, item in value.items()}


def _offline_like(original, value):
    # Follow the native object's containers even for nested tuples and integer
    # armour tables. Copy each changed row so the stock parameters stay intact.
    if isinstance(value, dict):
        if set(value) == {'$derive', '$set', '$drop'}:
            source = value['$derive']
            original = GameParams.data[source[0].encode('ascii')]
            for part in source[1:]:
                part = part.encode('ascii')
                original = getattr(original, part) if isinstance(original, GPData) else original[part]
            attrs = dict(original.iteritems())
            for key in value['$drop']:
                del attrs[key.encode('ascii')]
            for key, incoming in value['$set'].iteritems():
                key = key.encode('ascii')
                if key == 'typeinfo':
                    data = _offline_value(incoming)
                    attrs[key] = TypeInfo(('Parameters', data['nation'], data['type'], data.get('species')))
                elif key == 'armor':
                    attrs[key] = {int(k): v for k, v in incoming.iteritems()}
                else:
                    attrs[key] = _offline_like(attrs.get(key), incoming)
            if isinstance(original, GPData):
                obj = GPData()
                obj.__dict__.update(attrs)
                return obj
            return attrs
        return {_offline_value(k): _offline_like(original.get(k) if isinstance(original, dict) else None, v)
                for k, v in value.iteritems()}
    if isinstance(value, list):
        seq = original if isinstance(original, (list, tuple)) else ()
        result = [_offline_like(seq[min(i, len(seq)-1)] if seq else None, x) for i, x in enumerate(value)]
        return tuple(result) if isinstance(original, tuple) else result
    if isinstance(original, float) and isinstance(value, (float, int, long)):
        return float(value)
    return _offline_value(value)


def _offline_load():
    import ResMgr

    result = _offline_original_load()
    section = ResMgr.openSection('content/offline_ships.json')
    if section is None:
        return result
    # Parsing the ship pack creates many short-lived, acyclic containers.
    # Let reference counting release the whole document before the next
    # cycle scan. Leave the engine's own loader and GC policy untouched.
    try:
        import gc
    except ImportError:
        gc = None
    resume = gc is not None and gc.isenabled()
    if resume:
        gc.disable()
    try:
        _offline_register(section.asBinary)
    finally:
        if resume:
            gc.enable()
    return result


def _offline_register(payload):
    import json
    document = json.loads(payload)
    if document['schema'] != 1 or document['build'] != 1219756:
        raise ValueError('Incompatible supplemental ship data')
    names, identities = {}, {}
    for name, values in document['records'].items():
        key = name.encode('ascii')
        base_name = values.get('$base', values.get('$template'))
        if base_name is None:
            attrs = {}
        else:
            base = GameParams.data[base_name.encode('ascii')]
            attrs = dict(base.iteritems())
        replacements = _offline_value(dict((key, val) for key, val in values.items()
                                           if key not in ('$base', '$template', '$components', '$remove')))
        for field in values.get('$remove', ()):
            del attrs[field.encode('ascii')]
        for field, part in values.get('$components', {}).iteritems():
            field = field.encode('ascii')
            attrs[field] = _offline_like(attrs.get(field), part)
        next_ships = replacements.pop('$nextShips', None)
        costs = replacements.pop('$researchCosts', None)
        attrs.update(replacements)
        if next_ships is not None:
            original = attrs['ShipUpgradeInfo']
            old_fields = dict(original.iteritems())
            upgrades = old_fields.copy()
            for module, targets in next_ships.items():
                former = old_fields[module]
                row = dict(former.iteritems())
                row['nextShips'] = targets
                if isinstance(former, GPData):
                    replacement = GPData()
                    replacement.__dict__.update(row)
                    upgrades[module] = replacement
                else:
                    upgrades[module] = row
            if costs is not None:
                upgrades.update(costs)
            if isinstance(original, GPData):
                replacement = GPData()
                replacement.__dict__.update(upgrades)
                attrs['ShipUpgradeInfo'] = replacement
            else:
                attrs['ShipUpgradeInfo'] = upgrades
        identity = attrs['id']
        if key in GameParams.data or identity in GameParams.dataByID or identity in identities:
            raise ValueError('Conflicting supplemental parameter: ' + key)
        typeinfo = attrs['typeinfo']
        attrs['typeinfo'] = TypeInfo(('Parameters', typeinfo['nation'], typeinfo['type'],
                                     typeinfo.get('species')))
        record = GPData()
        record.__dict__.update(attrs)
        names[key] = identities[identity] = record
    # Use the native per-ship allow list. This preserves every stock hull,
    # tier restriction, slot, regional rule and unique upgrade.
    for name, targets in document.get('xiUpgrades', {}).iteritems():
        item = GameParams.data[name.encode('ascii')]
        additional = [key.encode('ascii') for key in targets]
        if (item.typeinfo.type!='Modernization' or
                any(key not in names or names[key].level!=11 or key in item.excludes for key in additional)):
            raise ValueError('Invalid XI upgrade entry')
        for key in additional:
            names[key].__dict__['offlineSupership'] = True
        # GPData records are immutable. Publish a fresh copy in both indexes
        # together with the supplemental ships, leaving all original lists intact.
        replacement = GPData()
        replacement.__dict__.update(dict(item.iteritems()))
        replacement.__dict__['ships'] = _offline_like(item.ships, list(item.ships)+additional)
        names[name.encode('ascii')] = identities[item.id] = replacement
    GameParams.data.update(names)
    GameParams.dataByID.update(identities)


load = _offline_load
'''
