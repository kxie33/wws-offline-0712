//! Resample movement only. Hits, commands, visibility and the native clock
//! continue to use their original deadlines.
use super::{GAME_TICKS_PER_SECOND, MotionTiming};
use serde_json::{Value, json};
use std::collections::{BTreeMap, VecDeque};
use std::f32::consts::{PI, TAU};

// One 21 Hz step plus a small scheduling margin. The client still gets
// a snapshot every 1/7 second, without another full tick of buffering.
const DELAY_US: u64 = 55_000;
const PLAYER: u32 = 1001;
const TRACE_TICKS: usize = 12 * GAME_TICKS_PER_SECOND as usize;

#[derive(Clone, Copy)]
struct Pose {
    us: u64,
    x: f32,
    z: f32,
    yaw: f32,
}

fn wrap(radians: f32) -> f32 {
    (radians + PI).rem_euclid(TAU) - PI
}

impl Pose {
    // AvatarUpdateNoAliasDetailed: id, x, y, z, roll, pitch, yaw.
    fn read(us: u64, data: &[u8]) -> Self {
        let scalar = |i: usize| f32::from_le_bytes(data[i..i + 4].try_into().unwrap());
        Self {
            us,
            x: scalar(4),
            z: scalar(12),
            yaw: scalar(24),
        }
    }

    fn write(self, data: &mut [u8]) {
        data[4..8].copy_from_slice(&self.x.to_le_bytes());
        data[12..16].copy_from_slice(&self.z.to_le_bytes());
        data[24..28].copy_from_slice(&self.yaw.to_le_bytes());
    }

    fn continuous(self, next: Self) -> bool {
        // Never draw a path to a reused spawn, a warp or across a long stall.
        next.us > self.us
            && next.us - self.us <= 100_000
            && (next.x - self.x).hypot(next.z - self.z) < 2.0
            && wrap(next.yaw - self.yaw).abs() < PI / 4.0
    }

    fn between(self, next: Self, us: u64) -> Self {
        let fraction = (us - self.us) as f32 / (next.us - self.us) as f32;
        Self {
            us,
            x: self.x + fraction * (next.x - self.x),
            z: self.z + fraction * (next.z - self.z),
            yaw: wrap(self.yaw + fraction * wrap(next.yaw - self.yaw)),
        }
    }

    fn trace(self) -> Value {
        json!([self.us, self.x, self.z, self.yaw.to_degrees()])
    }
}

#[derive(Default)]
pub(super) struct Sampler {
    origin_us: Option<u64>,
    phase_us: Option<u64>,
    tracks: BTreeMap<u32, VecDeque<Pose>>,
    interpolated: u64,
    fallback: u64,
    recent: VecDeque<Value>,
}

impl Sampler {
    pub(super) fn forget(&mut self, id: u32) {
        self.tracks.remove(&id);
    }

    pub(super) fn observe(&mut self, id: u32, data: &[u8], time: Option<u64>, arrival_us: u64) {
        let Some(us) = time.filter(|&t| t <= arrival_us) else {
            self.forget(id);
            return;
        };
        // Both processes use elapsed time, but the worker starts simulating
        // after the scene loads. Estimate this offset from the least delayed
        // batch. A slow IPC read must never push the next deadline back.
        let offset = arrival_us - us;
        self.origin_us = Some(self.origin_us.map_or(offset, |old| old.min(offset)));
        let next = Pose::read(us, data);
        let track = self.tracks.entry(id).or_default();
        if track.back().is_some_and(|p| p.us == us) {
            track.pop_back();
        }
        if track.back().is_some_and(|p| !p.continuous(next)) {
            track.clear();
        }
        if track.len() == 4 {
            track.pop_front();
        }
        track.push_back(next);
    }

    pub(super) fn sample(
        &mut self,
        tick: u32,
        pending: &mut BTreeMap<u32, Vec<u8>>,
        timing: &MotionTiming,
    ) {
        let Some(origin) = self.origin_us else { return };
        // A faster batch refines our estimate of the worker start time. Slew
        // by at most 0.2 ms per tick instead of turning a 10 ms correction
        // into one long movement step. Re-anchor after a full step of drift.
        let phase = match self.phase_us {
            Some(old) if old.saturating_sub(origin) < 47_619 => old.saturating_sub(200).max(origin),
            _ => origin,
        };
        self.phase_us = Some(phase);
        let boundary = u64::from(tick) * 1_000_000 / u64::from(GAME_TICKS_PER_SECOND);
        let target = boundary.saturating_sub(phase + DELAY_US);
        // Only fresh entities are eligible. Do not repeat the last packet for
        // sunk, hidden or withdrawn ships, even if their history is available.
        self.tracks.retain(|id, _| pending.contains_key(id));
        let mut player = None;
        let mut ally = None;
        let mut closest = f32::INFINITY;
        for (id, data) in pending.iter_mut() {
            let Some(track) = self.tracks.get(id) else { continue };
            let raw = *track.back().unwrap();
            let pair = track.iter().zip(track.iter().skip(1))
                .find(|(a, b)| a.us <= target && target <= b.us);
            let shown = if let Some((a, b)) = pair {
                let pose = a.between(*b, target);
                pose.write(data);
                self.interpolated += 1;
                pose
            } else {
                // Preserve the latest authoritative packet on startup, gaps
                // and discontinuities. Never extrapolate a turn.
                self.fallback += 1;
                raw
            };
            if *id == PLAYER {
                player = Some((raw, shown));
            } else if let Some((_, own)) = player {
                // The ordered fleet uses 1001 for the player, 1002+ for
                // escorts and 2001+ for enemies. This is diagnostic only.
                let gap = (own.x - shown.x).hypot(own.z - shown.z);
                if *id < 2001 && gap < closest {
                    closest = gap;
                    ally = Some((*id, raw, shown));
                }
            }
        }
        if let Some((raw, shown)) = player {
            if self.recent.len() == TRACE_TICKS {
                self.recent.pop_front();
            }
            self.recent.push_back(json!({
                "tick": tick, "targetUs": target, "batches": timing.sources_since_snapshot,
                "gapMs": timing.latest_snapshot.map(|t| t.elapsed().as_millis() as u64),
                "queueMs": timing.frame_age_ms, "raw": raw.trace(), "sent": shown.trace(),
                "ally": ally.map(|(id, a, b)| json!({
                    "id": id, "raw": a.trace(), "sent": b.trace()
                }))
            }));
        }
    }

    pub(super) fn diagnostics(&self) -> Value {
        json!({
            "delayUs": DELAY_US, "interpolatedPoses": self.interpolated,
            "fallbackPoses": self.fallback, "poseFields": ["simulationUs","x","z","yawDeg"],
            "recentPlayer": self.recent,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wows_base::SHIP_POSITION_BYTES;

    fn packet(id: u32, pose: Pose) -> Vec<u8> {
        let mut data = vec![0; SHIP_POSITION_BYTES];
        data[..4].copy_from_slice(&id.to_le_bytes());
        pose.write(&mut data);
        data
    }

    #[test]
    fn fleet_turns_on_a_common_grid_despite_two_four_batch_alternation() {
        let mut sampler = Sampler::default();
        let mut pending = BTreeMap::new();
        let mut previous: Option<Pose> = None;
        let mut next = 1u64;
        let mut sizes = Vec::new();
        // Physics started 9 ms before a native tick. Alternating 4/14 ms
        // completion latency moves the last frame across the wire deadline.
        let zero = 36_000_000 - 9_000;
        for tick in 253..=392 {
            let boundary = u64::from(tick) * 1_000_000 / 7;
            let before = next;
            loop {
                let us = (next * 1_000_000 + 10) / 21;
                let arrival = zero + us + if next % 2 == 1 { 4_000 } else { 14_000 };
                if arrival > boundary {
                    break;
                }
                let yaw = 3.12 + 0.10 * us as f32 * 1e-6;
                for id in PLAYER..PLAYER + 32 {
                    let pos = Pose {
                        us,
                        x: (id - PLAYER) as f32 * 3. + 27. * yaw.cos(),
                        z: 27. * yaw.sin(),
                        yaw: wrap(yaw),
                    };
                    let bytes = packet(id, pos);
                    sampler.observe(id, &bytes, Some(us), arrival);
                    pending.insert(id, bytes);
                }
                next += 1;
            }
            sizes.push(next - before);
            sampler.sample(tick, &mut pending, &MotionTiming::default());
            let p = Pose::read(0, &pending[&PLAYER]);
            if let Some(old) = previous {
                assert!((wrap(p.yaw - old.yaw) - 0.10 / 7.).abs() < 0.00001);
                assert!(((p.x - old.x).hypot(p.z - old.z) - 2.7 / 7.).abs() < 0.0001);
            }
            for (&id, row) in &pending {
                let q = Pose::read(0, row);
                assert!((q.x - p.x - (id - PLAYER) as f32 * 3.).abs() < 0.00002);
                assert_eq!((q.z, q.yaw), (p.z, p.yaw));
            }
            previous = Some(p);
            pending.clear();
        }
        assert_eq!(&sizes[..4], &[3, 2, 4, 2]);
        assert_eq!(sampler.fallback, 0);
        assert_eq!(sampler.interpolated, 32 * 140);
        assert_eq!(sampler.recent.len(), TRACE_TICKS);
        let last = sampler.recent.back().unwrap();
        assert_eq!(last["tick"], 392);
        assert_eq!(last["ally"]["id"], 1002);
        assert_eq!(last["sent"][0], last["ally"]["sent"][0]);
    }

    #[test]
    fn faster_worker_batches_do_not_shift_the_grid_in_one_step() {
        let mut sampler = Sampler::default();
        let mut pending = BTreeMap::new();
        for (us, latency, tick) in [(930_000, 14_000, 7), (1_070_000, 4_000, 8)] {
            for time in [us, us + 40_000] {
                let data = packet(PLAYER, Pose { us: time, x: 0., z: 0., yaw: 0. });
                sampler.observe(PLAYER, &data, Some(time), time + latency);
                pending.insert(PLAYER, data);
            }
            sampler.sample(tick, &mut pending, &MotionTiming::default());
        }
        assert_eq!(sampler.recent[0]["targetUs"], 931_000);
        assert_eq!(sampler.recent[1]["targetUs"], 1_074_057);
        assert_eq!(sampler.fallback, 0);
    }

    #[test]
    fn gaps_respawns_and_untimed_updates_never_extrapolate_or_revive_a_ship() {
        let mut sampler = Sampler::default();
        let mut pending = BTreeMap::new();
        for (us, x) in [(850_000, 1.), (900_000, 2.), (950_000, 300.)] {
            let data = packet(PLAYER, Pose { us, x, z: 0., yaw: 0. });
            sampler.observe(PLAYER, &data, Some(us), us);
            pending.insert(PLAYER, data);
        }
        sampler.sample(7, &mut pending, &MotionTiming::default());
        assert_eq!(Pose::read(0, &pending[&PLAYER]).x, 300.);
        assert_eq!(sampler.tracks[&PLAYER].len(), 1);
        let data = packet(PLAYER, Pose { us: 0, x: 301., z: 0., yaw: 0. });
        sampler.observe(PLAYER, &data, Some(1_100_000), 1_100_000);
        assert_eq!(sampler.tracks[&PLAYER].len(), 1);
        sampler.observe(PLAYER, &data, None, 1_100_000);
        assert!(!sampler.tracks.contains_key(&PLAYER));
        sampler.observe(PLAYER, &data, Some(1_200_000), 1_200_000);
        pending.clear();
        sampler.sample(9, &mut pending, &MotionTiming::default());
        assert!(pending.is_empty() && sampler.tracks.is_empty());
    }
}
