"""Local main-gun data. Keep client IDs on the wire and ship-specific rounds in battle."""
import json
import os


def load(catalog):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'main-battery.json')
    if not os.path.isfile(path):
        return {}
    with open(path, 'rb') as stream:
        overlay = json.load(stream)
    if overlay.get('schema') != 1:
        raise ValueError('Unsupported main battery overlay')
    rounds = overlay['rounds']
    for name, shell in rounds.items():
        if shell['ammoType'] not in ('HE', 'AP', 'CS') or min(shell[p] for p in (
                'bulletSpeed', 'bulletDiametr', 'bulletMass', 'alphaDamage')) <= 0:
            raise ValueError('Invalid main battery projectile ' + name)
        if shell['ammoType'] == 'CS':
            tracer = catalog['shells'].get(str(shell.get('tracerID')), {})
            if (tracer.get('ammoType') != 'AP' or shell.get('alphaPiercingCS', 0.) <= 0
                    or shell.get('burnProb') != 0.):
                raise ValueError('Invalid SAP projectile ' + name)
        # Only the status-effect lookup uses this private key. A secondary
        # or a different hull may still fire the legacy projectile by ID.
        key = 'main:' + name
        shell['fireKey'] = key
        if shell['ammoType'] == 'HE':
            shell['inclusiveHE'] = True
        catalog['shells'][key] = shell
        catalog['projectiles'][key] = shell.get('burnProb', 0.)
    return overlay


def fit(overlay, guns, sid, hull, artillery):
    key = '%s/%s/%s' % (sid, hull, artillery)
    bank = overlay.get('banks', {}).get(key)
    if bank is None:
        return guns
    if [row[0] for row in guns['ammo']] != bank['previous']:
        raise ValueError('Stale main battery overlay for ' + key)
    previous = dict(zip(guns['ammoTypes'], guns['ammo']))
    ammo, kinds, overrides = [], [], {}
    sap = None
    for item, name in bank['slots']:
        if name is None:
            # Keep legacy-only slots and SAP surrogates unchanged.
            ammo.append(previous[item])
            kinds.append(item)
        else:
            shell = overlay['rounds'][name]
            ammo.append([item, shell['bulletSpeed'], 0, 0])
            if shell['ammoType'] == 'CS':
                sap = len(kinds)
            kinds.append(shell['ammoType'])
            overrides[str(item)] = shell
    if sap is not None:
        # Reports, campaigns and the old ammunition selector only speak
        # HE/AP. Combat uses the real CS round from the slot override.
        kinds[sap] = 'AP' if 'HE' in kinds else 'HE'
    if not ammo or len(set(row[0] for row in ammo)) != len(ammo) or len(set(kinds)) != len(kinds):
        raise ValueError('Invalid main battery slots for ' + key)
    result = dict(guns, ammo=ammo, ammoTypes=kinds, shellOverrides=overrides)
    if sap is not None:
        result['sapIndex'] = sap
    return result
