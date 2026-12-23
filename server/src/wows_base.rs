//! WoWS 1219756 BaseApp adaptation. Transport IDs inherited from 13699633 until verified.
use std::collections::{BTreeMap, HashMap};
use std::io;
use std::net::{IpAddr, SocketAddr};
use std::sync::Arc;
use std::time::{Duration, Instant};

use blowfish::Blowfish;
use rand::RngCore;
use wgtk::app::base::element::{LoginKey, SessionKey};
use wgtk::net::bundle::{Bundle, NextElementReader, BUNDLE_PACKET_CAP};
use wgtk::net::element::{DebugElementFixed as Fixed, DebugElementVariable16 as Variable};
use wgtk::net::proto::Protocol;
use wgtk::net::socket::PacketSocket;
use std::io::Write;
use wgtk::net::element::{Element, ElementLength};
use wgtk::app::client::element::{SetGameTime, TickSync, UpdateFrequencyNotification};

mod motion;

// The 1219756 client's BigWorld.getServerTickDuration returns 1000/7 ms.
// Derive both clock messages from elapsed time so stalls do not shift the clock.
const GAME_TICKS_PER_SECOND: u8 = 7;

// Yield to the native movement clock even when the response directory or
// client socket stays busy. Never interrupt an individual response or bundle.
pub struct BattleWork {
    deadline: Instant,
}

impl BattleWork {
    const SLICE: Duration = Duration::from_millis(4);

    pub fn new(start: Instant) -> Self {
        Self { deadline: start + Self::SLICE }
    }

    pub fn yield_due(&mut self, now: Instant) -> bool {
        if now < self.deadline { return false; }
        self.deadline = now + Self::SLICE;
        true
    }
}

fn game_ticks(elapsed: Duration) -> u32 {
    let ticks = elapsed.as_nanos() * u128::from(GAME_TICKS_PER_SECOND) / 1_000_000_000;
    ticks.min(u128::from(u32::MAX)) as u32
}

fn battle_tick(elapsed: Duration, previous: &mut Option<u32>) -> Option<u32> {
    let tick = game_ticks(elapsed);
    if previous.replace(tick) == Some(tick) {
        return None;
    }
    Some(tick)
}

/// Explicitly framed local protocol messages used by the battle adapter. Keeping
/// the length kind with the payload avoids silently treating fixed messages as
/// variable messages and desynchronising the native client's bundle reader.
struct WireElement { id: u8, length_bytes: u8, data: Vec<u8> }
impl Element<()> for WireElement {
    fn write_length(&self, _: &()) -> io::Result<ElementLength> {
        Ok(match self.length_bytes {
            0 => ElementLength::Fixed(self.data.len() as u32),
            1 => ElementLength::Variable8,
            2 => ElementLength::Variable16,
            3 => ElementLength::Variable24,
            4 => ElementLength::Variable32,
            _ => return Err(io::ErrorKind::InvalidInput.into()),
        })
    }
    fn write(&self, output: &mut dyn Write, _: &()) -> io::Result<u8> {
        output.write_all(&self.data)?; Ok(self.id)
    }
    fn read_length(_: &(), _: u8) -> io::Result<ElementLength> { Err(io::ErrorKind::Unsupported.into()) }
    fn read(_: &mut dyn io::Read, _: &(), _: usize, _: u8) -> io::Result<Self> { Err(io::ErrorKind::Unsupported.into()) }
}

struct Pending { ip: IpAddr, cipher: Arc<Blowfish>, expires: Instant }
struct Peer { key: u32, authenticated: bool, account_created: bool, player_type: u16, heard: Instant, sent_keepalive: Instant }

const SHIP_POSITION: u8 = 28;
const SHIP_POSITION_BYTES: usize = 28;

#[derive(Default)]
struct MotionTiming {
    source_batches: u64,
    latest_source: Option<Instant>,
    max_source_gap: Duration,
    snapshots: u64,
    latest_snapshot: Option<Instant>,
    max_snapshot_gap: Duration,
    empty_ticks: u64,
    pending_empty_ticks: u64,
    first_snapshot: Option<Instant>,
    slow_snapshots: u64,
    sources_since_snapshot: u64,
    frame_age_ms: Option<u64>,
    worst_gap: Option<serde_json::Value>,
}

impl MotionTiming {
    fn worker_frame(&mut self, published_ms: u64, received_ms: u64) {
        // Wall-clock changes must never feed the monotonic game clock.
        if let Some(age) = received_ms.checked_sub(published_ms) {
            self.frame_age_ms = self.frame_age_ms.max(Some(age));
        }
    }

    fn source_batch(&mut self, now: Instant) {
        self.source_batches += 1;
        self.sources_since_snapshot += 1;
        if let Some(previous) = self.latest_source.replace(now) {
            self.max_source_gap = self.max_source_gap.max(now.duration_since(previous));
        }
    }

    fn snapshot(&mut self, now: Instant, carries_positions: bool) {
        if carries_positions {
            self.snapshots += 1;
            let first = *self.first_snapshot.get_or_insert(now);
            if let Some(previous) = self.latest_snapshot.replace(now) {
                let gap = now.duration_since(previous);
                if gap > Duration::from_millis(200) { self.slow_snapshots += 1; }
                if gap > self.max_snapshot_gap {
                    self.max_snapshot_gap = gap;
                    self.worst_gap = Some(serde_json::json!({
                        "sinceFirstSnapshotMs": now.duration_since(first).as_millis() as u64,
                        "sourceBatches": self.sources_since_snapshot,
                        "maxWorkerFrameAgeMs": self.frame_age_ms,
                        "lastSourceAgeMs": self.latest_source.map(|t| now.duration_since(t).as_millis() as u64),
                        "clockOnlyTicks": self.pending_empty_ticks,
                    }));
                }
            }
            self.sources_since_snapshot = 0;
            self.frame_age_ms = None;
            self.empty_ticks += std::mem::take(&mut self.pending_empty_ticks);
        } else if self.latest_snapshot.is_some() {
            // Only count misses bounded by actual snapshots. The clock also
            // runs without ship updates during loading and results.
            self.pending_empty_ticks += 1;
        }
    }

    fn diagnostics(&self) -> serde_json::Value {
        serde_json::json!({
            "sourceBatches": self.source_batches,
            "maxSourceGapMs": self.max_source_gap.as_secs_f64() * 1000.,
            "snapshots": self.snapshots,
            "clockOnlyTicksBetweenSnapshots": self.empty_ticks,
            "maxSnapshotGapMs": self.max_snapshot_gap.as_secs_f64() * 1000.,
            "snapshotsOver200Ms": self.slow_snapshots,
            "worstSnapshotGap": self.worst_gap,
        })
    }
}

pub struct WowsBase {
    socket: PacketSocket,
    protocol: Protocol,
    pending: HashMap<u32, Pending>,
    peers: HashMap<SocketAddr, Peer>,
    component_count: u8,
    player_name: String,
    started: Instant,
    battle_clock_started: Instant,
    battle_clock_due: bool,
    received_packets: u64,
    keepalives_sent: u64,
    requests: Vec<(SocketAddr, Option<u32>, u16, u8, Vec<u8>)>,
    pending_replies: HashMap<(SocketAddr, u32), Instant>,
    ship_positions: BTreeMap<u32, Vec<u8>>,
    sampler: motion::Sampler,
    motion_timing: MotionTiming,
}

impl WowsBase {
    fn queue_client_resource(&mut self, address: SocketAddr, id: u8, data: Vec<u8>) -> io::Result<()> {
        if !self.peers.get(&address).is_some_and(|peer| peer.authenticated && peer.account_created) {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        if !matches!(id,14|15) || data.len()>65_535 { return Err(io::ErrorKind::InvalidInput.into()); }
        let entity_type = self.peers[&address].player_type;
        self.requests.push((address,None,entity_type,id,data));
        Ok(())
    }
    /// Replies belong to the authenticated request's peer and can be sent once.
    pub fn push_reply(&mut self, address: SocketAddr, request_id: u32, data: Vec<u8>) -> io::Result<usize> {
        if data.len() > 60_000 { return Err(io::ErrorKind::InvalidInput.into()); }
        let Some(created) = self.pending_replies.remove(&(address, request_id)) else { return Ok(0); };
        if created.elapsed() > Duration::from_secs(30)
            || !self.peers.get(&address).is_some_and(|peer| peer.authenticated) { return Ok(0); }
        let mut bundle = Bundle::new();
        bundle.element_writer().write_simple_reply(Variable::<0> { data }, request_id)?;
        self.protocol.channel(address, None).prepare(&mut bundle, true);
        self.socket.send_bundle(&bundle, address)?;
        Ok(1)
    }
    pub fn push_wire_framed(&mut self, id: u8, length_bytes: u8, data: Vec<u8>) -> io::Result<usize> {
        if data.len() > 256_000 || id == 0xff || length_bytes > 4 { return Err(io::ErrorKind::InvalidInput.into()); }
        let addresses = self.peers.iter().filter_map(|(address, peer)| peer.account_created.then_some(*address)).collect::<Vec<_>>();
        for address in &addresses {
            let mut bundle = Bundle::new();
            if id == 5 && data.get(4..6) == Some(&[1, 0]) {
                // Anchor the native interpolation clock before creating the
                // battle entity. A new scene gets a new movement clock.
                self.battle_clock_started = Instant::now();
                self.motion_timing = MotionTiming::default();
                bundle.element_writer().write_simple(UpdateFrequencyNotification {
                    frequency: GAME_TICKS_PER_SECOND, unknown: 1, game_time: 0,
                })?;
            }
            bundle.element_writer().write_simple(WireElement { id, length_bytes, data: data.clone() })?;
            self.protocol.channel(*address, None).prepare(&mut bundle, true);
            self.socket.send_bundle(&bundle, *address)?;
            if id == 5 && data.len() >= 6 {
                self.ship_positions.clear();
                self.sampler = motion::Sampler::default();
                self.peers.get_mut(address).unwrap().player_type = u16::from_le_bytes([data[4], data[5]]);
                self.battle_clock_due = data[4..6] == [1, 0];
            }
        }
        Ok(addresses.len())
    }
    pub fn push_wire_updates(&mut self, updates: Vec<(u8, u8, Vec<u8>)>, live_positions: bool, simulation_us: Option<u64>) -> io::Result<usize> {
        let mut bundle = Bundle::new();
        let mut used = 0;
        let mut peers = 0;
        let mut position_peers = None;
        let arrival_us = self.battle_clock_started.elapsed().as_micros() as u64;
        for (id, width, data) in updates {
            if id == 0xff || width > 4 || data.len() > 256_000 {
                return Err(io::ErrorKind::InvalidInput.into());
            }
            if id == SHIP_POSITION && width == 0 && data.len() == SHIP_POSITION_BYTES {
                let entity = u32::from_le_bytes(data[..4].try_into().unwrap());
                if live_positions {
                    self.sampler.observe(entity, &data, simulation_us, arrival_us);
                    self.ship_positions.insert(entity, data);
                    peers = *position_peers.get_or_insert_with(|| {
                        let count = self.peers.values().filter(|peer| peer.account_created && peer.player_type == 1).count();
                        if count != 0 { self.motion_timing.source_batch(Instant::now()); }
                        count
                    });
                    continue;
                }
                // A transition sends its own ordered position immediately.
                // An older sample must not follow it in the next clock packet.
                self.ship_positions.remove(&entity);
                self.sampler.forget(entity);
            }
            // Keep large elements on the existing separately fragmented
            // path. A small batch fits entirely in one reliable packet.
            let extended = width == 1 && data.len() >= 255;
            let size = 1 + usize::from(width) + data.len() + if extended { 4 } else { 0 };
            if used + size > BUNDLE_PACKET_CAP && used != 0 {
                peers = self.send_live_bundle(&mut bundle)?;
                bundle.clear();
                used = 0;
            }
            if size > BUNDLE_PACKET_CAP || extended || id == 5 {
                if used != 0 {
                    self.send_live_bundle(&mut bundle)?;
                    bundle.clear();
                    used = 0;
                }
                peers = self.push_wire_framed(id, width, data)?;
            } else {
                bundle.element_writer().write_simple(WireElement { id, length_bytes: width, data })?;
                used += size;
            }
        }
        if used != 0 {
            peers = self.send_live_bundle(&mut bundle)?;
        }
        Ok(peers)
    }

    fn send_live_bundle(&mut self, bundle: &mut Bundle) -> io::Result<usize> {
        let mut count = 0;
        for (&address, peer) in &self.peers {
            if peer.account_created {
                self.protocol.channel(address, None).prepare(bundle, true);
                self.socket.send_bundle(bundle, address)?;
                count += 1;
            }
        }
        Ok(count)
    }
    // Account client methods from build 1219756. The bundle writer handles
    // the Variable8 extended length for multi-operation inventory updates.
    pub fn send_account_call(&mut self, name: &str, data: Vec<u8>) -> io::Result<usize> {
        if name == "changeName" {
            let (&size, bytes) = data.split_first().ok_or(io::ErrorKind::InvalidData)?;
            if usize::from(size) != bytes.len() {
                return Err(io::ErrorKind::InvalidData.into());
            }
            let player_name = std::str::from_utf8(bytes).map_err(|_| io::ErrorKind::InvalidData)?;
            self.set_player_name(player_name)?;
        }
        let (slot, width) = match name {
            "onAccountReallyCreated" => (1,Some(0)),
            "onPrepareingForBattle" => (2,Some(0)),
            "curVersion_release_7_12_0_1219756" => (3,Some(0)),
            "getNationForTutorial" => (7,Some(1)),
            "onDequeued" => (9,Some(1)),
            "onActionFailed" => (25,Some(4)),
            "setServerTime" => (26,Some(4)),
            "receiveActiveShip" => (28,Some(4)),
            "onActivateTask" => (30,Some(4)),
            "onUnlockTask" => (31,Some(4)),
            "onDeactivateTask" => (38,Some(5)),
            "onGameRoomStateInit" => (47,Some(8)),
            "onGetMapsList" => (59,None),
            "onGetDisabledMapsList" => (61,None),
            "changeName" => (62,None),
            "onEnqueued" => (74,None),
            "onQueueInfoReceived" => (75,None),
            "receiveChanges" => (78,None),
            "receiveTransactionState" => (81,None),
            "onChangeLootbox" => (85,None),
            "onGetLootboxRewards" => (86,None),
            _ => return Err(io::ErrorKind::InvalidInput.into())
        };
        if width.is_some_and(|n| data.len()!=n) || data.len()>65_535 {return Err(io::ErrorKind::InvalidInput.into());}
        let addresses = self.peers.iter().filter_map(|(a, p)|
            (p.account_created && p.authenticated && p.player_type == 3).then_some(*a)).collect::<Vec<_>>();
        for address in &addresses {
            let mut bundle=Bundle::new();
            bundle.element_writer().write_simple(Fixed::<26, 0>{data:[]})?;
            bundle.element_writer().write_simple(WireElement { id:68+slot, length_bytes:u8::from(width.is_none()), data:data.clone() })?;
            self.protocol.channel(*address,None).prepare(&mut bundle,true);
            self.socket.send_bundle(&bundle,*address)?;
        }
        Ok(addresses.len())
    }
    pub fn push_resource(&mut self, resource_id: u16, description: &[u8], data: &[u8]) -> io::Result<usize> {
        // Keep each resource element below the UDP MTU. The native client's
        // bundle-fragment path has not yet been validated for large elements.
        const CHUNK_SIZE: usize = 1000;
        if description.len() > 1000 || data.len() > CHUNK_SIZE * 256 { return Err(io::ErrorKind::InvalidInput.into()); }
        let addresses = self.peers.iter().filter_map(|(address, peer)| peer.account_created.then_some(*address)).collect::<Vec<_>>();
        for address in &addresses {
            let mut header = resource_id.to_le_bytes().to_vec();
            write_packed_blob(&mut header, description);
            let mut bundle = Bundle::new();
            bundle.element_writer().write_simple(Variable::<0x3d> { data: header })?;
            self.protocol.channel(*address, None).prepare(&mut bundle, true);
            self.socket.send_bundle(&bundle, *address)?;
            let chunks = if data.is_empty() { vec![&[][..]] } else { data.chunks(CHUNK_SIZE).collect::<Vec<_>>() };
            let count = chunks.len();
            for (index, chunk) in chunks.into_iter().enumerate() {
                let mut fragment = resource_id.to_le_bytes().to_vec();
                fragment.extend_from_slice(&[index as u8, u8::from(index + 1 == count)]);
                fragment.extend_from_slice(chunk);
                let mut bundle = Bundle::new();
                bundle.element_writer().write_simple(Variable::<0x3e> { data: fragment })?;
                self.protocol.channel(*address, None).prepare(&mut bundle, true);
                self.socket.send_bundle(&bundle, *address)?;
            }
        }
        Ok(addresses.len())
    }
    pub fn bind(address: SocketAddr, component_count: u8) -> io::Result<Self> {
        if !address.ip().is_loopback() { return Err(io::ErrorKind::PermissionDenied.into()); }
        Ok(Self { socket: PacketSocket::bind(address)?, protocol: Protocol::new(),
            pending: HashMap::new(), peers: HashMap::new(), component_count, player_name: "OfflinePlayer".into(), started: Instant::now(), battle_clock_started: Instant::now(), battle_clock_due: false, received_packets: 0, keepalives_sent: 0, requests: Vec::new(), pending_replies: HashMap::new(), ship_positions: BTreeMap::new(), sampler: motion::Sampler::default(), motion_timing: MotionTiming::default() })
    }

    pub fn set_player_name(&mut self, name: &str) -> io::Result<()> {
        if name.is_empty() || name.len() > 96 || name.chars().any(char::is_control) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        self.player_name = name.to_owned();
        Ok(())
    }

    pub fn use_legacy_framing(&mut self) { self.socket.use_legacy_framing(); }

    pub fn address(&self) -> io::Result<SocketAddr> { self.socket.addr() }

    pub fn in_battle(&self) -> bool {
        self.peers.values().any(|peer| peer.account_created && peer.player_type == 1)
    }

    pub fn worker_frame(&mut self, published_ms: u64, received_ms: u64) {
        self.motion_timing.worker_frame(published_ms, received_ms);
    }

    /// Called only under the existing isolated --battle-experiment gate.
    /// Build 1219756 registers tickSync as a single-byte timestamp. Only
    /// Avatar (entity 1) is in battle, Account (entity 3) stays on port time.
    pub fn sync_battle_clock(&mut self, previous: &mut Option<u32>) -> io::Result<()> {
        if std::mem::take(&mut self.battle_clock_due) { *previous = None; }
        let Some(tick) = battle_tick(self.battle_clock_started.elapsed(), previous) else {
            return Ok(());
        };
        // Use the unwrapped tick index. The wire byte wraps every 256 ticks.
        self.send_battle_snapshot(tick)
    }

    fn send_battle_snapshot(&mut self, tick: u32) -> io::Result<()> {
        // The client timestamps filter input with its current server tick.
        // Keep one fresh position per ship under each tick, in the same packet
        // as its clock. The 1219756 client expects these packets on the reliable
        // stream. Coalesce before sending to keep the queue free of duplicates.
        let mut positions = std::mem::take(&mut self.ship_positions);
        let carries_positions = !positions.is_empty();
        if carries_positions {
            self.sampler.sample(tick, &mut positions, &self.motion_timing);
        }
        let mut bundles = vec![Bundle::new()];
        bundles[0].element_writer().write_simple(TickSync { tick: tick as u8 })?;
        let mut used = 2;
        for data in positions.into_values() {
            if used + 1 + SHIP_POSITION_BYTES > BUNDLE_PACKET_CAP {
                let mut bundle = Bundle::new();
                bundle.element_writer().write_simple(TickSync { tick: tick as u8 })?;
                bundles.push(bundle);
                used = 2;
            }
            bundles.last_mut().unwrap().element_writer().write_simple(WireElement {
                id: SHIP_POSITION, length_bytes: 0, data,
            })?;
            used += 1 + SHIP_POSITION_BYTES;
        }
        let mut sent = false;
        for (&address, peer) in &self.peers {
            if !peer.account_created || peer.player_type != 1 { continue; }
            for bundle in &mut bundles {
                self.protocol.channel(address, None).prepare(bundle, true);
                self.socket.send_bundle(bundle, address)?;
            }
            sent = true;
        }
        if sent { self.motion_timing.snapshot(Instant::now(), carries_positions); }
        Ok(())
    }

    pub fn take_requests(&mut self) -> Vec<(SocketAddr, Option<u32>, u16, u8, Vec<u8>)> {
        let mut requests = std::mem::take(&mut self.requests);
        // Avatar 43 only replaces cursor[weapon] (entity prefix + <3fB>).
        // Collapse adjacent samples before writing IPC files. A shot, a lock,
        // another weapon or any request with a reply is always a barrier.
        requests.dedup_by(|later, earlier| {
            if let ((a, None, 1, 43, new), (b, None, 1, 43, old)) = (later, earlier) {
                if a == b && new.len() == 17 && old.len() == 17
                    && new[..4] == [0; 4] && old[..4] == [0; 4]
                    && matches!(new[16], 0 | 2) && new[16] == old[16] {
                    std::mem::swap(new, old);
                    return true;
                }
            }
            false
        });
        requests
    }

    pub fn diagnostics(&self) -> serde_json::Value {
        serde_json::json!({"packetsReceived": self.received_packets, "keepalivesSent": self.keepalives_sent,
            "motion": self.motion_timing.diagnostics(),
            "resampling": self.sampler.diagnostics(),
            "peers": self.peers.values().map(|peer| serde_json::json!({"authenticated":peer.authenticated,
                "accountCreated":peer.account_created,"secondsSinceKeepalive":peer.sent_keepalive.elapsed().as_secs_f64(),
                "secondsSinceHeard":peer.heard.elapsed().as_secs_f64()})).collect::<Vec<_>>()})
    }

    pub fn stage_session(&mut self, ip: IpAddr, cipher: Arc<Blowfish>) -> io::Result<u32> {
        if !ip.is_loopback() { return Err(io::ErrorKind::PermissionDenied.into()); }
        self.pending.retain(|_, item| item.expires > Instant::now());
        if self.pending.len() >= 32 { return Err(io::ErrorKind::WouldBlock.into()); }
        let ticket = loop { let key = rand::rngs::OsRng.next_u32(); if key != 0 && !self.pending.contains_key(&key) { break key; } };
        self.pending.insert(ticket, Pending { ip, cipher, expires: Instant::now() + Duration::from_secs(30) });
        Ok(ticket)
    }

    pub fn poll(&mut self, interval: Duration) -> io::Result<Option<String>> {
        self.peers.retain(|_, peer| peer.heard.elapsed() < Duration::from_secs(60));
        self.pending_replies.retain(|(address, _), created| created.elapsed() < Duration::from_secs(30) && self.peers.contains_key(address));
        for (address, packet) in self.protocol.take_resends(Duration::from_millis(300), Duration::from_secs(10)) {
            self.socket.send(&packet, address)?;
        }
        let keepalive_addresses = self.peers.iter().filter_map(|(address, peer)| {
            (peer.authenticated && peer.sent_keepalive.elapsed() >= Duration::from_secs(2)).then_some(*address)
        }).collect::<Vec<_>>();
        for address in keepalive_addresses {
            let mut bundle = Bundle::new();
            // Battle snapshots already keep Avatar connections alive and
            // advance their clock. A second clock can recalibrate the filter.
            if self.peers[&address].player_type == 1 { continue; }
            bundle.element_writer().write_simple(SetGameTime { game_time: game_ticks(self.started.elapsed()) })?;
            self.protocol.channel(address, None).prepare(&mut bundle, true);
            self.socket.send_bundle(&bundle, address)?;
            self.keepalives_sent += 1;
            self.peers.get_mut(&address).unwrap().sent_keepalive = Instant::now();
        }
        self.socket.set_recv_timeout(Some(interval.max(Duration::from_millis(1))))?;
        let (mut packet, address) = match self.socket.recv() {
            Ok(value) => value,
            Err(error) if matches!(error.kind(), io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut) => return Ok(None),
            Err(error) => return Err(error),
        };
        self.received_packets += 1;
        let diagnostic = if self.received_packets <= 180 {
            packet.read_config_locked_ref().ok().map(|locked| format!("wows-packet-config {:?}", locked.config()))
        } else { None };
        // WoWS sends delayed unreliable packets with a preceding reliable
        // marker that can be older than our already-accepted reliable stream.
        // The toolkit's WoT equality check rejects their payloads forever.
        // Remove this ordering hint after authenticated loopback decryption;
        // keep reliability, sequences and acknowledgments intact.
        let adjusted = packet.read_config_locked_ref().ok().and_then(|locked| {
            (!locked.config().reliable() && locked.config().last_reliable_sequence_num().is_some())
                .then(|| locked.config().clone())
        });
        if let Some(mut config) = adjusted {
            packet.set_len(config.footer_offset());
            config.clear_last_reliable_sequence_num();
            packet.write_config(&mut config);
        }
        let Ok(mut channel) = self.protocol.accept(packet, address) else { return Ok(Some(diagnostic.unwrap_or_else(|| "wows-idle-packet".into()))); };
        if let Some(peer) = self.peers.get_mut(&address).filter(|peer| peer.authenticated) {
            peer.heard = Instant::now();
        }
        let bundles = channel.pop_bundles().collect::<Vec<_>>();
        let mut events = Vec::new();
        if let Some(diagnostic) = diagnostic { events.push(diagnostic); }

        let mut response = Bundle::new();
        for bundle in bundles {
        let mut reader = bundle.element_reader();
        while let Some(next) = reader.next() {
            let NextElementReader::Element(element) = next else { return Err(io::Error::new(io::ErrorKind::InvalidData, "Unexpected BaseApp reply")); };
            let id = element.id();
            match id {
                0 => {
                    let request = element.read_simple::<LoginKey>()?;
                    let Some(request_id) = request.request_id else { return Err(io::ErrorKind::InvalidData.into()); };
                    let key = request.element.login_key;
                    let Some(pending) = self.pending.get(&key) else { return Ok(Some("wows-base-ticket-rejected".into())); };
                    if pending.ip != address.ip() || pending.expires < Instant::now() { return Ok(Some("wows-base-ticket-expired".into())); }
                    let pending = self.pending.remove(&key).unwrap();
                    let session_key = rand::rngs::OsRng.next_u32();
                    self.socket.set_encryption(address, pending.cipher);
                    self.peers.insert(address, Peer { key: session_key, authenticated: false, account_created: false, player_type: 3, heard: Instant::now(), sent_keepalive: Instant::now() });
                    response.element_writer().write_simple_reply(SessionKey { session_key }, request_id)?;
                    self.protocol.off_channel(address).prepare(&mut response, false);
                    self.socket.send_bundle(&response, address)?;
                    return Ok(Some("wows-base-session-established".into()));
                }
                1 => {
                    let value = element.read_simple::<Fixed<1, 4>>()?.element.data;
                    let Some(peer) = self.peers.get_mut(&address) else { return Err(io::ErrorKind::PermissionDenied.into()); };
                    if u32::from_le_bytes(value) != peer.key { return Err(io::ErrorKind::PermissionDenied.into()); }
                    peer.authenticated = true;
                    peer.heard = Instant::now();
                }
                9 => {
                    element.read_simple::<Fixed<9, 0>>()?;
                    let Some(peer) = self.peers.get_mut(&address).filter(|peer| peer.authenticated) else { return Err(io::ErrorKind::PermissionDenied.into()); };
                    if !peer.account_created {
                        let payload = account_creation(self.component_count, &self.player_name);
                        response.element_writer().write_simple(Variable::<5> { data: payload })?;
                        peer.account_created = true;
                        events.push("wows-account-creation-sent".to_string());
                    }
                }
                12 => { element.read_simple::<Fixed<12, 0>>()?; }
                // Movement and entity-update requests share bundles with
                // exposed methods. Consume their native lengths so a valid
                // live-world packet cannot desynchronise the bundle reader.
                2 => { element.read_simple::<Fixed<2, 17>>()?; events.push("wows-avatar-update-implicit".into()); }
                3 => { element.read_simple::<Fixed<3, 22>>()?; events.push("wows-avatar-update-explicit".into()); }
                4 => { element.read_simple::<Fixed<4, 20>>()?; events.push("wows-ward-update-implicit".into()); }
                5 => { element.read_simple::<Fixed<5, 29>>()?; events.push("wows-ward-update-explicit".into()); }
                6 => { element.read_simple::<Fixed<6, 0>>()?; }
                7 => { element.read_simple::<Fixed<7, 4>>()?; }
                8 => {
                    let data = element.read_simple::<Variable<8>>()?.element.data;
                    events.push(format!("wows-entity-update-request bytes={}", data.len()));
                }
                10 => { element.read_simple::<Fixed<10, 4>>()?; }
                13 => { element.read_simple::<Fixed<13, 0>>()?; }
                14 | 15 => {
                    let data = element.read_simple::<Variable<14>>()?.element.data;
                    events.push(format!("wows-client-resource id={id:#04x} bytes={}", data.len()));
                    self.queue_client_resource(address,id,data)?;
                }
                11 => { element.read_simple::<Fixed<11, 1>>()?; self.peers.remove(&address); events.push("wows-base-disconnected".to_string()); }
                0x10..=0xfe => {
                    let request = element.read_simple::<Variable<17>>()?;
                    let data = request.element.data;
                    let player_type = self.peers.get(&address).map(|peer| peer.player_type).unwrap_or(3);
                    if !(player_type == 1 && matches!(id,42|43|155)) {
                        events.push(format!("wows-base-method id={id:#04x} bytes={}", data.len()));
                    }
                    if player_type == 3 && id == 146 && data.len() == 8
                        && self.peers.get(&address).is_some_and(|peer| peer.authenticated && peer.account_created) {
                        // Account.checkGamePing -> Account.onCheckGamePing, client slot 48.
                        response.element_writer().write_simple(Fixed::<26, 0> { data: [] })?;
                        response.element_writer().write_simple(Fixed::<116, 8> { data: data.try_into().unwrap() })?;
                    } else if player_type == 1 && id == 155 && data.len() == 8
                        && self.peers.get(&address).is_some_and(|p| p.authenticated && p.account_created) {
                        response.element_writer().write_simple(Fixed::<26, 0> { data: [] })?;
                        // 1219756 Avatar.onCheckGamePing is also client slot 48.
                        response.element_writer().write_simple(Fixed::<116, 8> { data: data.try_into().unwrap() })?;
                    } else if self.peers.get(&address).is_some_and(|peer| peer.authenticated) {
                        if let Some(request_id) = request.request_id {
                            if self.pending_replies.len() >= 1024 { return Err(io::ErrorKind::WouldBlock.into()); }
                            self.pending_replies.insert((address, request_id), Instant::now());
                        }
                        self.requests.push((address, request.request_id, player_type, id, data));
                    }
                }
                _ => return Err(io::Error::new(io::ErrorKind::InvalidData, format!("Unsupported WoWS BaseApp element {id:#04x}"))),
            }
        }
        }
        if !response.is_empty() {
            self.protocol.channel(address, None).prepare(&mut response, true);
            self.socket.send_bundle(&response, address)?;
        }
        Ok(Some(if events.is_empty() { "wows-idle-packet".into() } else { events.join("; ") }))
    }
}

#[cfg(test)]
mod battle_clock_tests {
    use super::*;

    #[test]
    fn current_client_tick_sync_is_one_byte() {
        // The 1219756 ClientInterface registers tickSync as element 19, fixed 1.
        let mut body = Vec::new();
        let id = TickSync { tick: 0xab }.write(&mut body, &()).unwrap();
        assert_eq!(id, 19);
        assert_eq!(body, [0xab]);
    }

    #[test]
    fn clock_skips_duplicate_frames_and_tracks_elapsed_after_stalls() {
        let mut previous = None;
        let mut sample = |ms| battle_tick(Duration::from_millis(ms), &mut previous);
        assert_eq!(sample(0), Some(0));
        assert_eq!(sample(25), None);
        assert_eq!(sample(142), None);
        assert_eq!(sample(143), Some(1));
        assert_eq!(sample(1_000), Some(7));
        assert_eq!(sample(36_570), Some(255));
        assert_eq!(sample(36_572), Some(256));
        assert_eq!(sample(36_900), Some(258));
        assert_eq!(sample(37_000), Some(259));
    }

    #[test]
    fn clock_tracks_full_twenty_minute_battle_through_wraps() {
        for interval in [25, 100, 250] {
            let mut previous = None;
            let mut low = 0u8;
            let mut total = 0u32;
            for ms in (0..=1_200_000).step_by(interval) {
                let elapsed = Duration::from_millis(ms);
                if let Some(tick) = battle_tick(elapsed, &mut previous) {
                    total += u32::from((tick as u8).wrapping_sub(low));
                    low = tick as u8;
                }
                assert_eq!(total, game_ticks(elapsed));
            }
            assert_eq!(total, 8_400);
        }
    }

    #[test]
    fn cursor_bursts_keep_the_last_aim_before_each_order() {
        let mut base = WowsBase::bind("127.0.0.1:0".parse().unwrap(), 1).unwrap();
        let address = "127.0.0.1:12000".parse().unwrap();
        let aim = |x: u8, weapon| {
            let mut data = vec![0; 17];
            data[4..8].copy_from_slice(&f32::from(x).to_le_bytes());
            data[16] = weapon;
            (address, None, 1, 43, data)
        };
        let shot = (address, None, 1, 45, vec![0; 4]);
        let mut reply = aim(6, 2);
        reply.1 = Some(7);
        let mut other = aim(8, 2);
        other.0 = "127.0.0.1:12001".parse().unwrap();
        base.requests = vec![aim(1,0), aim(2,0), aim(3,0), shot.clone(), aim(4,0),
            aim(5,2), reply.clone(), aim(7,2), other.clone()];
        assert_eq!(base.take_requests(), vec![aim(3,0), shot, aim(4,0), aim(5,2), reply, aim(7,2), other]);
        assert!(base.take_requests().is_empty());
    }

    #[test]
    fn busy_socket_and_slow_response_batches_service_the_movement_clock() {
        let start = Instant::now();
        for (count, ms) in [(128, 1), (16, 77)] {
            let mut work = BattleWork::new(start);
            let mut previous = Some(0);
            let mut ticks = Vec::new();
            let mut checks = 0;
            for i in 1..=count {
                let elapsed = Duration::from_millis(i * ms);
                if work.yield_due(start + elapsed) {
                    checks += 1;
                    if let Some(tick) = battle_tick(elapsed, &mut previous) {
                        ticks.push(tick as u8);
                    }
                }
            }
            assert_eq!(checks, if ms == 1 { 32 } else { 16 });
            // Even a 1.232 s response batch serves all eight due ticks.
            assert_eq!(ticks, (1..=game_ticks(Duration::from_millis(count * ms)) as u8).collect::<Vec<_>>());
        }
    }

    #[test]
    fn motion_timing_distinguishes_source_gaps_and_unsent_positions() {
        let mut timing = MotionTiming::default();
        let start = Instant::now();
        let at = |ms| start + Duration::from_millis(ms);
        timing.snapshot(at(0), false);
        timing.source_batch(at(130));
        timing.snapshot(at(143), true);
        timing.snapshot(at(286), false);
        timing.source_batch(at(315));
        timing.worker_frame(300, 315);
        timing.worker_frame(420, 415);
        timing.worker_frame(410, 415);
        timing.source_batch(at(415));
        timing.snapshot(at(429), true);
        timing.source_batch(at(535));
        timing.snapshot(at(572), true);
        timing.snapshot(at(715), false);
        let diagnostics = timing.diagnostics();
        assert_eq!(diagnostics["sourceBatches"], 4);
        assert_eq!(diagnostics["snapshots"], 3);
        assert_eq!(diagnostics["clockOnlyTicksBetweenSnapshots"], 1);
        assert_eq!(diagnostics["maxSourceGapMs"], 185.);
        assert_eq!(diagnostics["maxSnapshotGapMs"], 286.);
        assert_eq!(diagnostics["snapshotsOver200Ms"], 1);
        assert_eq!(diagnostics["worstSnapshotGap"], serde_json::json!({
            "sinceFirstSnapshotMs": 286, "sourceBatches": 2, "maxWorkerFrameAgeMs": 15,
            "lastSourceAgeMs": 14, "clockOnlyTicks": 1,
        }));
    }
}

#[cfg(test)]
mod resource_tests {
    use super::*;
    #[test]
    fn account_name_change_updates_the_active_port_and_future_logins() {
        use wgtk::net::element::DebugElementVariable8;

        let mut base = WowsBase::bind("127.0.0.1:0".parse().unwrap(), 0).unwrap();
        let client = PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
        base.peers.insert(client.addr().unwrap(), Peer { key: 1, authenticated: true, account_created: true,
            player_type: 3, heard: Instant::now(), sent_keepalive: Instant::now() });
        let name = "海风 07";
        let mut data = Vec::new();
        write_packed_blob(&mut data, name.as_bytes());

        assert_eq!(base.send_account_call("changeName", data.clone()).unwrap(), 1);
        assert_eq!(base.player_name, name);
        assert!(base.send_account_call("changeName", vec![2, b'x']).is_err());
        assert_eq!(base.player_name, name);

        let (packet, peer) = client.recv().unwrap();
        let mut protocol = Protocol::new();
        let mut channel = protocol.accept(packet, peer).unwrap();
        let bundle = channel.next_bundle().unwrap();
        let mut reader = bundle.element_reader();
        let NextElementReader::Element(selector) = reader.next().unwrap() else { panic!("missing account selector") };
        selector.read_simple::<Fixed<26, 0>>().unwrap();
        let NextElementReader::Element(rename) = reader.next().unwrap() else { panic!("missing account name update") };
        assert_eq!(rename.read_simple::<DebugElementVariable8<130>>().unwrap().element.data, data);
        assert!(reader.next().is_none());
    }

    #[test]
    fn live_movement_and_entity_requests_do_not_hide_following_avatar_method() {
        let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
        let client=PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        let address=client.addr().unwrap();
        base.peers.insert(address,Peer{key:1,authenticated:true,account_created:true,player_type:1,
            heard:Instant::now(),sent_keepalive:Instant::now()});
        let mut bundle=Bundle::new();
        bundle.element_writer().write_simple(Fixed::<2,17>{data:[0;17]}).unwrap();
        bundle.element_writer().write_simple(Variable::<8>{data:vec![0xe9,3,0,0,0]}).unwrap();
        bundle.element_writer().write_simple(Variable::<145>{data:vec![]}).unwrap();
        let mut protocol=Protocol::new();
        protocol.channel(base.address().unwrap(),None).prepare(&mut bundle,true);
        client.send_bundle(&bundle,base.address().unwrap()).unwrap();
        let event=base.poll(Duration::from_secs(1)).unwrap().unwrap();
        assert!(event.contains("wows-avatar-update-implicit"));
        assert!(event.contains("wows-entity-update-request bytes=5"));
        assert_eq!(base.take_requests(),vec![(address,None,1,145,vec![])]);
    }
    #[test]
    fn live_method_variable8_small_and_oversized_payloads_round_trip() {
        use wgtk::net::element::DebugElementVariable8;
        for size in [0usize, 69, 254, 255, 4096] {
            let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
            let client=PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
            client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
            let address=client.addr().unwrap();
            base.peers.insert(address,Peer{key:1,authenticated:true,account_created:true,player_type:1,
                heard:Instant::now(),sent_keepalive:Instant::now()});
            let expected=(0..size).map(|n|(n%251) as u8).collect::<Vec<_>>();
            assert_eq!(base.push_wire_framed(161,1,expected.clone()).unwrap(),1);
            let mut protocol=Protocol::new();
            let mut actual=None;
            for _ in 0..64 {
                let (packet,peer)=client.recv().unwrap();
                let mut channel=protocol.accept(packet,peer).unwrap();
                if let Some(bundle)=channel.next_bundle() {
                    match bundle.element_reader().next().unwrap() {
                        NextElementReader::Element(element)=>{
                            actual=Some(element.read_simple::<DebugElementVariable8<161>>().unwrap().element.data);
                        },
                        _=>panic!("Expected native live method"),
                    }
                    break;
                }
            }
            assert_eq!(actual,Some(expected));
            assert_eq!(base.push_wire_framed(161,5,vec![]).unwrap_err().kind(),io::ErrorKind::InvalidInput);
        }
    }
    #[test]
    fn new_avatar_starts_with_a_zero_based_movement_clock() {
        let mut base = WowsBase::bind("127.0.0.1:0".parse().unwrap(), 1).unwrap();
        let client = PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
        let address = client.addr().unwrap();
        base.peers.insert(address, Peer { key: 1, authenticated: true, account_created: true,
            player_type: 3, heard: Instant::now(), sent_keepalive: Instant::now() });
        base.battle_clock_started = Instant::now() - Duration::from_secs(90);
        base.ship_positions.insert(1001, vec![0;28]);
        let mut avatar = vec![0;6];
        avatar[4] = 1;
        assert_eq!(base.push_wire_framed(5, 0, avatar.clone()).unwrap(), 1);
        assert!(base.ship_positions.is_empty());
        assert_eq!(base.peers[&address].player_type, 1);

        let mut protocol = Protocol::new();
        let (packet, peer) = client.recv().unwrap();
        let mut channel = protocol.accept(packet, peer).unwrap();
        let bundle = channel.next_bundle().unwrap();
        let mut reader = bundle.element_reader();
        let NextElementReader::Element(clock) = reader.next().unwrap() else { panic!("missing battle clock") };
        let clock = clock.read_simple::<UpdateFrequencyNotification>().unwrap().element;
        assert_eq!((clock.frequency, clock.game_time), (7, 0));
        let NextElementReader::Element(create) = reader.next().unwrap() else { panic!("missing avatar") };
        assert_eq!(create.read_simple::<Fixed<5,6>>().unwrap().element.data.as_slice(), avatar);
        assert!(reader.next().is_none());
    }
    #[test]
    fn scene_transition_batches_positions_before_the_next_event() {
        let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
        let client=PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
        let address=client.addr().unwrap();
        base.peers.insert(address,Peer{key:1,authenticated:true,account_created:true,player_type:1,
            heard:Instant::now(),sent_keepalive:Instant::now()});
        let position = vec![4;28];
        let entity = u32::from_le_bytes(position[..4].try_into().unwrap());
        base.ship_positions.insert(entity, vec![0;28]);
        assert_eq!(base.push_wire_updates(vec![(28,0,position.clone()),(26,0,vec![])],false,None).unwrap(),1);
        assert!(base.ship_positions.is_empty());
        let (packet,peer)=client.recv().unwrap();
        assert!(packet.read_config_locked_ref().unwrap().config().reliable());
        let mut protocol=Protocol::new();
        let mut channel=protocol.accept(packet,peer).unwrap();
        let bundle=channel.next_bundle().unwrap();
        let mut reader=bundle.element_reader();
        let NextElementReader::Element(first)=reader.next().unwrap() else { panic!("missing position") };
        assert_eq!(first.read_simple::<Fixed<28,28>>().unwrap().element.data.as_slice(),position);
        let NextElementReader::Element(last)=reader.next().unwrap() else { panic!("missing selector") };
        assert!(last.read_simple::<Fixed<26,0>>().unwrap().element.data.is_empty());
        assert!(reader.next().is_none());
    }
    #[test]
    fn fleet_motion_is_coalesced_per_tick_in_its_own_reliable_snapshot() {
        use wgtk::net::element::DebugElementVariable8;
        let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
        let client=PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
        let address=client.addr().unwrap();
        base.peers.insert(address,Peer{key:1,authenticated:true,account_created:true,player_type:1,
            heard:Instant::now(),sent_keepalive:Instant::now()});
        let minimap=vec![7;220];
        let mut updates=vec![];
        for index in 0..24 {
            updates.push((28,0,vec![index;28]));
        }
        let mut freshest = vec![0;28];
        freshest[4] = 42;
        updates.push((28,0,freshest.clone()));
        updates.push((26,0,vec![]));
        updates.push((149,1,minimap.clone()));
        assert_eq!(base.push_wire_updates(updates,true,None).unwrap(),1);
        base.send_battle_snapshot(256 + 73).unwrap();
        assert!(base.ship_positions.is_empty());
        let mut protocol=Protocol::new();
        let (packet,peer)=client.recv().unwrap();
        assert!(packet.read_config_locked_ref().unwrap().config().reliable());
        let mut channel=protocol.accept(packet,peer).unwrap();
        let bundle=channel.next_bundle().unwrap();
        let mut reader=bundle.element_reader();
        let NextElementReader::Element(selector)=reader.next().unwrap() else { panic!("missing selector") };
        assert!(selector.read_simple::<Fixed<26,0>>().unwrap().element.data.is_empty());
        let NextElementReader::Element(element)=reader.next().unwrap() else { panic!("missing minimap") };
        assert_eq!(element.read_simple::<DebugElementVariable8<149>>().unwrap().element.data,minimap);
        assert!(reader.next().is_none());
        let (packet,peer)=client.recv().unwrap();
        assert!(packet.read_config_locked_ref().unwrap().config().reliable());
        let mut channel=protocol.accept(packet,peer).unwrap();
        let bundle=channel.next_bundle().unwrap();
        let mut reader=bundle.element_reader();
        let NextElementReader::Element(clock)=reader.next().unwrap() else { panic!("missing movement clock") };
        assert_eq!(clock.read_simple::<TickSync>().unwrap().element.tick,73);
        for index in 0..24 {
            let NextElementReader::Element(element)=reader.next().unwrap() else { panic!("missing position") };
            let expected = if index == 0 { freshest.clone() } else { vec![index;28] };
            assert_eq!(element.read_simple::<Fixed<28,28>>().unwrap().element.data.as_slice(),expected);
        }
        assert!(reader.next().is_none());
    }
    #[test]
    fn account_creation_1219756_contains_only_three_properties() {
        let p = account_creation(0, "OfflinePlayer");
        assert_eq!(&p[..8], &[1,0,0,0,3,0,0,13]);
        assert_eq!(&p[8..21], b"OfflinePlayer");
        assert_eq!(&p[21..29], &1i64.to_le_bytes());
        assert_eq!(&p[29..], &[0; 8]);
        let name = "海风07";
        let renamed = account_creation(0, name);
        assert_eq!(renamed[7] as usize, name.len());
        assert_eq!(&renamed[8..8 + name.len()], name.as_bytes());
    }
    #[test]
    fn fragmented_reply_1219756() { fragmented_reply(true); }
    #[test]
    fn large_native_reply_round_trips_over_fragmented_loopback_udp_once() { fragmented_reply(false); }
    fn fragmented_reply(legacy: bool) {
        let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
        let mut client=PacketSocket::bind("127.0.0.1:0".parse().unwrap()).unwrap();
        if legacy { base.use_legacy_framing(); client.use_legacy_framing(); }
        client.set_recv_timeout(Some(Duration::from_secs(2))).unwrap();
        let address=client.addr().unwrap();
        base.peers.insert(address,Peer{key:1,authenticated:true,account_created:true,player_type:3,
            heard:Instant::now(),sent_keepalive:Instant::now()});
        base.pending_replies.insert((address,71),Instant::now());
        let expected=vec![42;16_000];
        assert_eq!(base.push_reply(address,71,expected.clone()).unwrap(),1);
        assert_eq!(base.push_reply(address,71,expected.clone()).unwrap(),0);
        let mut protocol=Protocol::new();
        let mut received=None;
        for _ in 0..64 {
            let (packet,peer)=client.recv().unwrap();
            let mut channel=protocol.accept(packet,peer).unwrap();
            if let Some(bundle)=channel.next_bundle() {
                match bundle.element_reader().next().unwrap() {
                    NextElementReader::Reply(reply)=>{
                        assert_eq!(reply.request_id(),71);
                        let response=reply.read_simple::<Variable<0>>().unwrap();
                        received=Some(response.data);
                    },
                    _=>panic!("Expected a single native reply"),
                }
                break;
            }
        }
        assert_eq!(received,Some(expected));
    }
    #[test]
    fn resources_require_an_authenticated_account_and_preserve_fragment_ids() {
        let mut base=WowsBase::bind("127.0.0.1:0".parse().unwrap(),1).unwrap();
        let address="127.0.0.1:12345".parse().unwrap();
        assert_eq!(base.queue_client_resource(address,14,vec![1]).unwrap_err().kind(),io::ErrorKind::PermissionDenied);
        base.peers.insert(address,Peer{key:1,authenticated:true,account_created:false,player_type:3,
            heard:Instant::now(),sent_keepalive:Instant::now()});
        assert!(base.queue_client_resource(address,14,vec![1]).is_err());
        base.peers.get_mut(&address).unwrap().account_created=true;
        base.queue_client_resource(address,14,vec![2,0,1,b'x']).unwrap();
        base.queue_client_resource(address,15,vec![2,0,0,1,42]).unwrap();
        let received=base.take_requests();
        assert_eq!(received,vec![(address,None,3,14,vec![2,0,1,b'x']),(address,None,3,15,vec![2,0,0,1,42])]);
        assert!(base.queue_client_resource(address,14,vec![0;65_536]).is_err());
        assert!(base.take_requests().is_empty());
    }
}

fn write_packed_blob(output: &mut Vec<u8>, value: &[u8]) {
    if value.len() < 255 { output.push(value.len() as u8); }
    else { output.push(255); output.extend_from_slice(&(value.len() as u32).to_le_bytes()[..3]); }
    output.extend_from_slice(value);
}

fn account_creation(component_count: u8, name: &str) -> Vec<u8> {
    let mut properties = Vec::new();
    write_packed_blob(&mut properties, name.as_bytes());
    properties.extend_from_slice(&1i64.to_le_bytes());
    properties.extend_from_slice(&0u64.to_le_bytes());
    debug_assert_eq!(component_count, 0);
    let mut payload = Vec::new();
    payload.extend_from_slice(&1u32.to_le_bytes());
    payload.extend_from_slice(&3u16.to_le_bytes());
    // The leading optional string is separate from the raw base-property stream.
    payload.push(0);
    payload.extend(properties);
    payload
}


