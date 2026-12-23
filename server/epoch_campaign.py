# coding: utf-8
"""Offline Five Epochs objectives. 1219756 cannot resolve PCQC014 in its native panel."""
from collections import namedtuple
import port_boxes

Task = namedtuple('Task', 'number stars levels classes metric goal signal count')
Chapter = namedtuple('Chapter', 'title levels required tasks')
# PCQC014, build 13699633. One pass over each chapter's eligible tasks per
# settled result. No extra campaign IDs are injected into the old client.
# A zero-star row is the chapter finale. Signal 0 denotes a collection crate.
def chapter(title, levels, required, rows):
    tasks = []
    for number, stars, kinds, metric, goal, signal, count in rows:
        tiers = {666: (6,8), 691: (8,10,11)}.get(number, levels)
        tasks.append(Task(number, stars, tiers, kinds.split(), metric, goal, signal, count))
    return Chapter(title, levels, required, tasks)


CHAPTERS = (
    chapter(u'初入海战', (2,3,4), 6, [
        (644, 1, '', 'ribbons', 210, 0, 1),
        (645, 2, '', 'credits', 750000, 0, 1),
        (646, 3, '', 'damage', 450000, 0, 1),
        (647, 2, 'Battleship', 'main', 120000, 14, 5),
        (648, 2, 'Battleship', 'kills', 5, 7, 5),
        (649, 2, 'Cruiser', 'xp', 6500, 12, 5),
        (650, 2, 'Destroyer', 'kills', 5, 30, 5),
        (651, 2, 'Destroyer', 'torpedoHits', 10, 17, 5),
        (652, 0, '', 'baseXP', 5500, 0, 1),
    ]),
    chapter(u'争夺制海权', (3,4,5,6), 7, [
        (653, 1, '', 'wins', 5, 0, 1),
        (654, 2, '', 'credits', 2000000, 0, 1),
        (655, 3, '', 'kills', 24, 0, 1),
        (656, 2, 'Battleship', 'fireCitadel', 15, 16, 6),
        (657, 2, 'Battleship', 'potential', 7000000, 8, 6),
        (658, 2, 'Cruiser', 'baseXP', 5400, 14, 6),
        (659, 2, 'Cruiser', 'mainHits', 360, 30, 6),
        (660, 2, 'Destroyer', 'capture', 8, 18, 6),
        (661, 2, 'Destroyer', 'torpedoHits', 14, 19, 6),
        (662, 0, '', 'xp', 40000, 0, 2),
    ]),
    chapter(u'海空协同', (5,6,7,8), 8, [
        (663, 1, '', 'damage', 400000, 0, 1),
        (664, 2, '', 'xp', 50000, 0, 1),
        (665, 3, '', 'top5', 14, 0, 1),
        (666, 2, 'AirCarrier', 'scouting', 250000, 14, 7),
        (667, 2, 'Battleship', 'damage', 500000, 7, 7),
        (668, 2, 'Cruiser', 'main', 250000, 12, 7),
        (669, 2, 'Cruiser', 'fireDamage', 60000, 30, 7),
        (670, 2, 'Destroyer AirCarrier', 'fireTorpedo', 20, 17, 7),
        (671, 2, 'Destroyer', 'torps', 150000, 16, 7),
        (672, 0, '', 'credits', 1800000, 0, 3),
    ]),
    chapter(u'舰队决战', (6,7,8,9), 9, [
        (673, 1, '', 'damage', 600000, 0, 1),
        (674, 2, '', 'credits', 4800000, 0, 1),
        (675, 3, '', 'kills', 32, 0, 1),
        (676, 2, 'Battleship', 'secondaryHits', 1000, 8, 8),
        (677, 2, 'Battleship', 'mainHits', 550, 8, 8),
        (678, 2, 'Cruiser', 'main', 540000, 30, 8),
        (679, 2, 'Cruiser', 'potential', 8000000, 18, 8),
        (680, 2, 'Destroyer', 'mainHits', 650, 19, 8),
        (681, 2, 'Destroyer', 'torpedoHits', 30, 14, 8),
        (682, 0, '', 'crewXP', 60000, 0, 4),
    ]),
    chapter(u'远洋主力', (8,9,10,11), 10, [
        (683, 1, '', 'damage', 800000, 0, 1),
        (684, 2, '', 'credits', 7000000, 0, 1),
        (685, 3, '', 'top3', 18, 0, 1),
        (686, 2, 'Battleship', 'potential', 16000000, 7, 10),
        (687, 2, 'Battleship', 'main', 1000000, 12, 10),
        (688, 2, 'Cruiser', 'citadel', 18, 30, 10),
        (689, 2, 'Cruiser', 'fires', 70, 17, 10),
        (690, 2, 'Destroyer', 'mainHits', 1750, 16, 10),
        (691, 2, 'AirCarrier', 'damage', 1200000, 8, 10),
        (692, 2, 'Destroyer', 'torps', 400000, 14, 10),
        (693, 0, '', 'baseXP', 10000, 0, 5),
    ]),
)

# Use compatible local signals; 1219756 lacks PCEF030, so use Equal Speed.
SIGNALS = {7:4287459248, 8:4286410672, 12:4282216368, 14:4280119216,
           16:4278022064, 17:4276973488, 18:4275924912, 19:4274876336, 30:4291653552}


def stars(progress, chapter):
    return sum(t.stars for t in chapter.tasks if progress.get(t.number,0) >= t.goal)


def unlocked(progress):
    for ch in CHAPTERS:
        yield ch
        key = ch.tasks[-1]
        if progress.get(key.number,0) < key.goal:
            break


def metrics(result, stats, points):
    earned = result.copy()
    rows = [row for _,row in stats.get('targets',())]
    ribbons = stats.get('ribbons',{})
    citadel = sum(row.get('citadel',0) for row in rows)
    # An interrupted match has earned damage and income, but no final team ranking.
    ranked = not result.get('estimated')
    earned.update(baseXP=points, wins=int(ranked and result['outcome']=='win'),
                  top3=int(ranked and stats.get('rank',999)<=3), top5=int(ranked and stats.get('rank',999)<=5),
                  scouting=stats.get('scouting',0), potential=stats.get('potential',0),
                  main=sum(row.get(('damage','main'),0) for row in rows),
                  torps=sum(row.get(('damage','torps'),0) for row in rows),
                  fireTorpedo=result.get('fires',0)+result.get('torpedoHits',0),
                  citadel=citadel, fireCitadel=result.get('fires',0)+citadel,
                  capture=sum(ribbons.get('RIBBON_'+k,0) for k in ('BASE_CAPTURE','BASE_CAPTURE_ASSIST')))
    earned['ribbons'] = (sum(v for k,v in ribbons.items() if k.startswith('RIBBON_')) +
                         sum(result.get(k,0) for k in ('mainHits','torpedoHits','bombHits',
                             'secondaryHits','planesDown','kills')) + citadel +
                         sum(row.get('disabled',0) for row in rows))
    return earned


def advance(state, result, ship, stats, points, add):
    progress = state.get('epochProgress', {})
    earned = metrics(result, stats, points)
    # Snapshot the gates. The result unlocking a finale or chapter cannot
    # also complete it. Unfinished side objectives remain playable.
    for ch in list(unlocked(progress)):
        ready = stars(progress,ch) >= ch.required
        for task in ch.tasks:
            if (not task.stars and not ready or ship['level'] not in task.levels
                    or task.classes and ship['species'] not in task.classes):
                continue
            before = progress.get(task.number,0)
            increment = earned.get(task.metric,0)
            if before >= task.goal or increment <= 0:
                continue
            progress[task.number] = min(task.goal,before+int(increment))
            if progress[task.number] == task.goal:
                if task.signal:
                    amount = add(state['storage'],SIGNALS[task.signal],task.count)
                    prize = 'signals'
                else:
                    queue = port_boxes._queue(state) + [34]*task.count
                    if task.number == 693:
                        queue.append(port_boxes.SUPER)
                    port_boxes._store(state,queue)
                    prize,amount = 'boxes',task.count
                loot = result.setdefault('taskLoot',[])
                loot.append([task.number,prize,amount,1])
                if task.number == 693:
                    loot.append([task.number,'super',1,1])
    if progress:
        state['epochProgress'] = progress
