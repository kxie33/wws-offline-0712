"""Local steering for fleet bots. All movement still runs through Driver."""
import math

from arena_effects import distance, direction, shift, SCALE, OCEAN_HALF_SIZE


def _angle(delta):
    return (delta+math.pi)%(2.*math.pi)-math.pi


class Navigation(object):
    def __init__(self,identity):
        self.next_plan = 0.
        self.interval = .78+.041*(identity%9)
        self.side = 1 if identity%2 else -1
        self.zone = self.leg = self.sample = None
        self.check_at = self.back_until = self.turn_until = 0.
        self.escape_turn = 0.
        self.progress = []
        self.exit_course = None
        self.next_exit_scan = 0.

    def patrol(self,now,driver,station,zone):
        """Keep a guard or capturer moving while it holds its assigned area."""
        if zone is None or station is None:
            self.leg = self.zone = None
            return station
        (x,z),radius = zone
        center = x,0.,z
        if self.zone!=(x,z):
            self.zone,self.leg = (x,z),None
        gap = distance(driver.position,center)
        if gap>radius*1.25:
            self.leg = None
            return station
        reach = min(radius*.53,max(20.,driver.turn/25.))
        if self.leg and distance(self.leg,center)<radius and distance(self.leg,driver.position)>reach and now<self.leg_until:
            return self.leg
        if self.leg is None and gap>.89*radius and distance(driver.position,station)>reach:
            return station
        radial = direction(center,driver.position)
        if self.leg is None:
            # A ship entering from any side takes the shorter initial turn.
            turn = _angle(driver.yaw-radial)
            if .15<abs(turn)<math.pi-.15:
                self.side = 1 if turn>0. else -1
        orbit = min(.82*radius,max(driver.turn/14.,radius*(.54+.11*(driver.identity%3))))
        for angle in (1.25,1.8,2.3,-1.25,-1.8):
            point = shift(center,radial+angle*self.side,orbit)
            if driver.clamp_to_map(point)!=point or distance(driver.position,point)<reach:
                continue
            if driver.terrain and not driver.terrain.water(point,11.):
                continue
            if angle<0.:
                self.side *= -1
            self.leg = point
            self.leg_until = now+max(40.,2.*distance(driver.position,point)/max(.5,driver.maximum*SCALE*.65))
            return point
        self.leg = None
        return station

    def stalled(self,now,driver):
        """Check net progress, including a bow pinned against another hull."""
        if now<self.check_at or self.exit_course is not None:
            return False
        old,self.sample = self.sample,driver.position
        self.check_at = now+10.
        self.progress = [(t,p) for t,p in self.progress if now-t<40.]
        self.progress.append((now,driver.position))
        # Alternating forward and reverse can look fast at every sample
        # without ever leaving a narrow cove.
        confined = len(self.progress)>=4 and all(distance(driver.position,p)<10.
                                                  for _,p in self.progress)
        return old is not None and now>12. and (distance(driver.position,old)<2.8 or confined)

    def _open_course(self,driver):
        """Pick one way out of a confined shoreline. Keep it across reversals."""
        terrain = driver.terrain
        if not terrain:
            return None
        center = driver.position
        clearance = driver.shore_clearance
        if terrain.water(center,clearance+11.):
            return None
        best = None
        for step in xrange(-12,12):
            angle = driver.yaw+step*math.pi/12.
            reach = 0.
            # A shoal can be clear at the endpoint while the hull's
            # clearance ring clips the intervening corner of the coast.
            drive = 1 if abs(step)<=6 else -1
            turn = abs(step) if drive>0 else 12-abs(step)
            bonus = -1.5*turn+drive*2.
            if best and 32.+bonus<=best[0]:
                continue
            for i in xrange(1,65):
                radius = i*.5
                p = shift(center,angle,radius)
                if driver.clamp_to_map(p)!=p or not terrain.water(p,clearance):
                    break
                reach = radius
            if reach<11.:
                continue
            score = reach+bonus
            if best is None or score>best[0]:
                best = score,angle if drive>0 else angle+math.pi,drive
        return best

    def leave_shore(self,now,driver):
        if self.exit_course is None:
            return False
        origin,heading,deadline = self.exit_course
        if now>=deadline or distance(origin,driver.position)>16.:
            self.exit_course = None
            self.sample = driver.position
            self.check_at = now+10.
            return False
        if abs(driver.speed)>1.:
            self.last_moving = now
        # Back and fill with the same intended heading until the preferred
        # direction is clear. Never translate a ship past the terrain clip.
        def room(sign,length):
            p = shift(driver.position,driver.yaw,sign*length)
            return (driver.clamp_to_map(p)==p and
                    driver.terrain.clip_water(driver.position,p,driver.shore_clearance)==p)
        def blocked_ahead():
            return not room(self.exit_drive,.25) or not room(self.exit_drive,.7)
        blocked = blocked_ahead()
        # A turn moves the hull sideways. Once aligned, the original ray
        # may now run into the shore. Rescan from here without resetting
        # the distance threshold or extending the recovery deadline.
        if blocked and now>=self.next_exit_scan and abs(_angle(heading-driver.yaw))<.04:
            self.next_exit_scan = now+5.
            course = self._open_course(driver)
            if course:
                _,heading,drive = course
                self.exit_course = origin,heading,deadline
                self.exit_drive = drive
                blocked = blocked_ahead()
        if (blocked or now-self.last_moving>max(8.,driver.response*.6)) and room(-self.exit_drive,.25):
            self.exit_drive = -self.exit_drive
            self.last_moving = now
        # With finite rudder response, setting the opposite helm only
        # after speed changes sign can undo the entire preceding turn.
        turn = max(-1.,min(1.,14.*_angle(heading-driver.yaw)))
        driver.steer = turn*self.exit_drive
        driver.throttle = .6 if self.exit_drive>0 else -.5
        if abs(driver.steer)>.4 and driver.rudder*driver.steer<.1 and abs(driver.speed)<1.:
            driver.throttle = 0.
        return True

    def back_off(self,now,driver):
        course = self._open_course(driver)
        self.progress = []
        self.leg = None
        if course:
            _,heading,drive = course
            self.exit_course = driver.position,heading,now+max(70.,10.*driver.response)
            self.exit_drive = drive
            self.next_exit_scan = now+5.
            self.last_moving = now
            self.back_until = self.turn_until = 0.
            self.check_at = self.exit_course[-1]
            return
        # Select open water on either beam. On a second failed attempt,
        # try the other side instead of returning to exactly the same rock.
        turn = -self.escape_turn if self.escape_turn else self.side
        stern = shift(driver.position,driver.yaw,-3.)
        reverse = (driver.clamp_to_map(stern)==stern and
                   (not driver.terrain or driver.terrain.water(stern,driver.shore_clearance)))
        for side in (turn,-turn):
            p = shift(driver.position,driver.yaw,-10. if reverse else 10.,side*12.)
            if driver.clamp_to_map(p)==p and (not driver.terrain or driver.terrain.water(p,driver.shore_clearance)):
                turn = side
                break
        self.escape_turn = turn
        self.back_until = now+(min(21.,6.+12./max(.35,driver.maximum*SCALE*.5)) if reverse else 0.)
        self.turn_until = self.back_until+6.
        self.check_at = self.turn_until+8.

    def steer(self,now,state,allies,seen):
        driver = state.driver
        if now<self.back_until:
            driver.steer,driver.throttle = -self.escape_turn,-.5
            return
        if now<self.turn_until:
            driver.steer,driver.throttle = self.escape_turn,.48
            return
        if driver.throttle<0.:
            return
        x,_,z = driver.position
        traffic = []
        for other in allies+seen:
            if other is state:
                continue
            d = other.driver
            dx,dz = d.position[0]-x,d.position[2]-z
            if dx*dx+dz*dz>118.**2:
                continue
            sep = max(29.,state.collider.radius+other.collider.radius+9.)
            if state.team==other.team:
                sep += 9.
            speed = d.speed*SCALE
            traffic.append((dx,dz,speed*math.sin(d.yaw),speed*math.cos(d.yaw),sep))
        desired = driver.steer
        throttle = driver.throttle
        bounds = driver.bounds or (-OCEAN_HALF_SIZE,-OCEAN_HALF_SIZE,OCEAN_HALF_SIZE,OCEAN_HALF_SIZE)
        west,south,east,north = bounds
        terrain = driver.terrain
        if not traffic and terrain is None and min(x-west,east-x,z-south,north-z)>90.:
            return
        # Test attainable turns, using rudder response and current speed.
        # Only friendly and currently spotted ships contribute to avoidance.
        best = float('inf')
        for rudder,power in ((desired,throttle),(1.,throttle),(-1.,throttle),
                             (0.,throttle),(desired,.33),(1.,.33),(-1.,.33)):
            penalty = 1.2*abs(desired-rudder)+1.8*abs(throttle-power)+.35*abs(driver.rudder-rudder)
            if penalty>=best:
                continue
            a,v,r = driver.yaw,driver.speed,driver.rudder
            px = pz = 0.
            for t in (5.,10.,15.,20.):
                nr = r+max(-10./driver.response,min(10./driver.response,rudder-r))
                nv = v+max(-driver.maximum*5./18.,min(driver.maximum*5./18.,driver.maximum*power-v))
                step = (v+nv)*2.5*SCALE
                rotation = (r+nr)*.5*step*15./driver.turn
                px += step*math.sin(a+.5*rotation)
                pz += step*math.cos(a+.5*rotation)
                v,r,a = nv,nr,a+rotation
                cx,cz = x+px,z+pz
                margin = min(cx-west,east-cx,cz-south,north-cz)
                if margin<15.:
                    penalty += 1.2*(15.-margin)
                if terrain:
                    if terrain.height(cx,cz)>=0.:
                        penalty += 45.
                    elif not terrain.water((cx,0.,cz),driver.shore_clearance+2.):
                        penalty += 12.
                for dx,dz,vx,vz,sep in traffic:
                    gap = math.hypot(px-dx-t*vx,pz-dz-t*vz)
                    if gap<sep:
                        penalty += ((sep-gap)/sep)**2*19.+max(0.,sep*.55-gap)
                if penalty>=best:
                    break
            if penalty<best:
                best = penalty
                driver.steer,driver.throttle = rudder,power
