"""Time a repeatable offline fleet without the client or a save (Python 2.7)."""
from __future__ import print_function
import argparse
import gc
import hashlib
import json
import math
import os
import random
import sys
import time


def battle(size, offset):
    from arena_air import AirWing
    from arena_codec import ArenaCodec
    from arena_fleet import FleetDuel, PLAYER, BOT
    from port_arena import native_ship, opponent
    from port_ships import _unfitted

    sid = 3761190608  # Musashi
    row = _unfitted(True)
    ship = native_ship(dict(ships=[(sid, row)], crews=(0, [], ({},))), sid)
    bot = opponent(sid)
    spawns = ((-330., 0., offset), (-330., 0., -offset))
    extras = []
    for team, first in enumerate((PLAYER, BOT)):
        for slot in xrange(1, size):
            extras.append(dict(id=first+slot, avatar=4+len(extras), account=-3-len(extras),
                               name=':Fleet %d-%02d:' % (team, slot), team=team, ship=bot,
                               yaw=math.pi if team == 0 else 0.,
                               position=(-330.+60.*slot, 0., spawns[team][2])))
    d = FleetDuel(ArenaCodec(), ship, bot, AirWing(sid, row), extras, armored=True, spawns=spawns)
    d.step_interval = 1./21.
    d.air.initial(d.w)
    d.initial()
    d.passive_target = False
    return d


def run(size, offset, seconds):
    random.seed(135)
    d = battle(size, offset)
    gc.collect()
    digest = hashlib.sha256()
    times = []
    count = 0
    for i in xrange(1, seconds*21+1):
        start = time.clock()
        messages = d.tick(i*d.step_interval)
        times.append((time.clock()-start)*1000)
        count += len(messages)
        digest.update(json.dumps(messages, sort_keys=True, separators=(',', ':')))
        if d.outcome:
            break
    return dict(team=size, offset=offset, ticks=len(times), packets=count, digest=digest.hexdigest(),
                total_ms=round(sum(times), 2), p95_ms=round(sorted(times)[int(.95*len(times))], 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', help='Installed server directory with data')
    parser.add_argument('--overlay', help='Staged Python modules to load first')
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--seconds', type=int, default=30)
    args = parser.parse_args()
    if args.rounds < 1 or args.seconds < 1:
        parser.error('rounds and seconds must be positive')
    sys.path.insert(0, os.path.abspath(args.server))
    if args.overlay:
        sys.path.insert(0, os.path.abspath(args.overlay))
    import arena_fleet
    print('Fleet code:', arena_fleet.__file__, file=sys.stderr)
    # Some controllers create their own unseeded RNGs. Seed those only in
    # this standalone process and keep trace output out of the JSON lines.
    init, output = random.Random.__init__, sys.stdout
    def seeded(self, seed=None):
        init(self, random.randrange(1000000) if seed is None else seed)
    try:
        random.Random.__init__ = seeded
        with open(os.devnull, 'w') as sink:
            sys.stdout = sink
            for n in xrange(args.rounds):
                for team, offset in ((12, 140.), (12, 440.), (4, 85.)):
                    print(json.dumps(run(team, offset, args.seconds), sort_keys=True), file=output)
                    output.flush()
    finally:
        random.Random.__init__, sys.stdout = init, output


if __name__ == '__main__':
    main()
