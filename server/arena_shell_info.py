# coding: utf-8
"""Encode player damage popups independently of ribbon and hit accounting."""
from arena_effects import PLAYER, MAIN, SECONDARY, BOMB, TORPEDO

# ShellInfoFlags from the client m843c4997.ShellInfoFlags
IS_INCOMING_SHELL = 1
WAS_PENETRATION = 2
IS_UNDER_WATER = 4
IS_SHIP_DEAD = 8
IS_STRAIGHT = 16
IS_RICOCHET = 32
IS_SPLASCHED = 64
ALL_MAIN_CALIBER = 128
ALL_TORPEDO = 256
ALL_ATBA = 512


def _pack_axis(value):
    value = max(-16.0, min(16.0, float(value)))
    return max(0, min(255, int(round((value / 32.0 + 0.5) * 255.0))))


def pack_vector3(position):
    """Match Lesta's unpackVector3: x<<16 | y<<8 | z, each byte [0,255] -> [-16,16)."""
    x, y, z = position[:3]
    return (_pack_axis(x) << 16) | (_pack_axis(y) << 8) | _pack_axis(z)


def shell_info_messages(w, contact):
    if contact.get('weapon') not in (MAIN, SECONDARY, BOMB, TORPEDO):
        return []
    owner, target = contact.get('owner'), contact.get('target')
    if owner != PLAYER and target != PLAYER:
        return []
    incoming = owner != PLAYER
    # Summary contacts can lack a vehicle ID. Keep their ribbons and stats,
    # but never send a popup with an invented or missing counterpart.
    other = owner if incoming else target
    if not other:
        return []
    flags = IS_INCOMING_SHELL if incoming else 0
    kind = contact.get('kind')
    if kind in ('penetration', 'citadel', 'overpenetration'):
        flags |= WAS_PENETRATION
    elif kind == 'ricochet':
        flags |= IS_RICOCHET
    position = contact.get('hitPosition') or contact.get('terminal') or contact.get('entry') or (0., 0., 0.)
    args = [
        int(contact.get('item') or 0),      # ammoId / GAMEPARAMS_ID
        int(flags),                        # ShellInfoFlags bit mask
        int(contact.get('material') or 0), # matId
        int(other),                        # anotherShipId
        int(contact.get('damage') or 0),   # hpDamage actually settled
        int(contact.get('shotID') or 0),   # shotID
        pack_vector3(position),            # packedShotPosition (ship-local hit point)
        0,                                 # packedShotDirection (unused by damage popups)
        0,                                 # shotYaw
        int(contact.get('salvoID', -1)),   # salvoID (main: volley, secondary: -1)
        [],                                # packedHitLocationStates (module icons optional)
    ]
    return [w.method('Avatar', 'receiveShellInfo', args)]
