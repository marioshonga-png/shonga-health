import asyncio
import datetime
import struct
import subprocess
import threading
from dbus_fast.aio import MessageBus
from dbus_fast import BusType, Variant
from shonga_health.database import get_conn

PA90_DEFAULT_MAC = "C0:09:DE:B7:46:67"
DEVICE_ID = 0x12345678
SMA_EPOCH_OFFSET = 946684800

WRITE_CHAR_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NOTIFY_CHAR_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

KEY_IDENTITY = 0x0301
KEY_SESSION = 0x0302
KEY_TIME = 0x0201
KEY_POWER = 0x0203
KEY_ACTIVITY = 0x0502
KEY_HEART_RATE = 0x0503
KEY_BLOOD_PRESSURE = 0x0504
KEY_SLEEP = 0x0505
KEY_BLOOD_OXYGEN = 0x0509
KEY_WORKOUT = 0x0506
KEY_WORKOUT2 = 0x050E

WORKOUT_MODES = {
    7: 'Walking', 8: 'Running', 9: 'Indoor Running', 10: 'Cycling', 11: 'Indoor Cycling',
    12: 'Swimming', 13: 'Climbing', 14: 'Hiking', 15: 'Trail Running', 16: 'Basketball',
    17: 'Football', 18: 'Badminton', 19: 'Tennis', 20: 'Table Tennis', 21: 'Yoga',
    22: 'Aerobic Exercise', 23: 'Spinning', 24: 'Jump Rope', 25: 'Boxing', 26: 'Weightlifting',
    27: 'Climb Stairs', 28: 'Rowing', 29: 'HIIT', 30: 'Strength Training', 47: 'Elliptical', 180: 'Fitness'
}

FLAG_UPDATE = 0x00
FLAG_READ = 0x10
FLAG_CREATE = 0x20

CRC16_TABLE = [
    0x0000, 0xC0C1, 0xC181, 0x0140, 0xC301, 0x03C0, 0x0280, 0xC241,
    0xC601, 0x06C0, 0x0780, 0xC741, 0x0500, 0xC5C1, 0xC481, 0x0440,
    0xCC01, 0x0CC0, 0x0D80, 0xCD41, 0x0F00, 0xCFC1, 0xCE81, 0x0E40,
    0x0A00, 0xCAC1, 0xCB81, 0x0B40, 0xC901, 0x09C0, 0x0880, 0xC841,
    0xD801, 0x18C0, 0x1980, 0xD941, 0x1B00, 0xDBC1, 0xDA81, 0x1A40,
    0x1E00, 0xDEC1, 0xDF81, 0x1F40, 0xDD01, 0x1DC0, 0x1C80, 0xDC41,
    0x1400, 0xD4C1, 0xD581, 0x1540, 0xD701, 0x17C0, 0x1680, 0xD641,
    0xD201, 0x12C0, 0x1380, 0xD341, 0x1100, 0xD1C1, 0xD081, 0x1040,
    0xF001, 0x30C0, 0x3180, 0xF141, 0x3300, 0xF3C1, 0xF281, 0x3240,
    0x3600, 0xF6C1, 0xF781, 0x3740, 0xF501, 0x35C0, 0x3480, 0xF441,
    0x3C00, 0xFCC1, 0xFD81, 0x3D40, 0xFF01, 0x3FC0, 0x3E80, 0xFE41,
    0xFA01, 0x3AC0, 0x3B80, 0xFB41, 0x3900, 0xF9C1, 0xF881, 0x3840,
    0x2800, 0xE8C1, 0xE981, 0x2940, 0xEB01, 0x2BC0, 0x2A80, 0xEA41,
    0xEE01, 0x2EC0, 0x2F80, 0xEF41, 0x2D00, 0xEDC1, 0xEC81, 0x2C40,
    0xE401, 0x24C0, 0x2580, 0xE541, 0x2700, 0xE7C1, 0xE681, 0x2640,
    0x2200, 0xE2C1, 0xE381, 0x2340, 0xE101, 0x21C0, 0x2080, 0xE041,
    0xA001, 0x60C0, 0x6180, 0xA141, 0x6300, 0xA3C1, 0xA281, 0x6240,
    0x6600, 0xA6C1, 0xA781, 0x6740, 0xA501, 0x65C0, 0x6480, 0xA441,
    0x6C00, 0xACC1, 0xAD81, 0x6D40, 0xAF01, 0x6FC0, 0x6E80, 0xAE41,
    0xAA01, 0x6AC0, 0x6B80, 0xAB41, 0x6900, 0xA9C1, 0xA881, 0x6840,
    0x7800, 0xB8C1, 0xB981, 0x7940, 0xBB01, 0x7BC0, 0x7A80, 0xBA41,
    0xBE01, 0x7EC0, 0x7F80, 0xBF41, 0x7D00, 0xBDC1, 0xBC81, 0x7C40,
    0xB401, 0x74C0, 0x7580, 0xB541, 0x7700, 0xB7C1, 0xB681, 0x7640,
    0x7200, 0xB2C1, 0xB381, 0x7340, 0xB101, 0x71C0, 0x7080, 0xB041,
    0x5000, 0x90C1, 0x9181, 0x5140, 0x9301, 0x53C0, 0x5280, 0x9241,
    0x9601, 0x56C0, 0x5780, 0x9741, 0x5500, 0x95C1, 0x9481, 0x5440,
    0x9C01, 0x5CC0, 0x5D80, 0x9D41, 0x5F00, 0x9FC1, 0x9E81, 0x5E40,
    0x5A00, 0x9AC1, 0x9B81, 0x5B40, 0x9901, 0x59C0, 0x5880, 0x9841,
    0x8801, 0x48C0, 0x4980, 0x8941, 0x4B00, 0x8BC1, 0x8A81, 0x4A40,
    0x4E00, 0x8EC1, 0x8F81, 0x4F40, 0x8D01, 0x4DC0, 0x4C80, 0x8C41,
    0x4400, 0x84C1, 0x8581, 0x4540, 0x8701, 0x47C0, 0x4680, 0x8641,
    0x8201, 0x42C0, 0x4380, 0x8341, 0x4100, 0x81C1, 0x8081, 0x4040,
]

def _calc_crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = CRC16_TABLE[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc

def _build_packet(ble_key: int, flag: int, payload: bytes = b"", header_flags: int = 0) -> bytes:
    body = bytes([(ble_key >> 8) & 0xFF, ble_key & 0xFF, flag]) + payload
    crc = _calc_crc16(body)
    return struct.pack(">BBHH", 0xAB, header_flags | 0x01, len(body), crc) + body

def _sma_ts_to_local_dt(sma_ts: int) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(sma_ts + SMA_EPOCH_OFFSET, tz=datetime.timezone.utc).replace(tzinfo=None)

async def _sync_pa90_ble(mac: str, on_log) -> str:
    mac = mac.upper()
    dev_prefix = f"/org/bluez/hci0/dev_{mac.replace(':', '_')}"
    rx_buf = bytearray()
    ack_queue = []
    parsed = {"battery": None, "steps_by_date": {}, "step_events": [], "hr": [], "bp": [], "sleep": [], "spo2": [], "workouts": []}

    def handle_rx(chunk: bytes):
        rx_buf.extend(chunk)
        while len(rx_buf) >= 9:
            if rx_buf[0] != 0xAB:
                rx_buf.pop(0)
                continue
            body_len = struct.unpack(">H", rx_buf[2:4])[0]
            total_len = 6 + body_len
            if len(rx_buf) < total_len:
                break
            frame = bytes(rx_buf[:total_len])
            del rx_buf[:total_len]
            if _calc_crc16(frame[6:]) != struct.unpack(">H", frame[4:6])[0]:
                continue
            hdr_flags, ble_key, key_flag = frame[1], (frame[6] << 8) | frame[7], frame[8]
            payload = frame[9:]
            on_log(f"RX key=0x{ble_key:04X} flag=0x{key_flag:02X} len={len(payload)}")
            if (hdr_flags & 0x10) == 0:
                ack_queue.append(_build_packet(ble_key, key_flag, b"", header_flags=0x10))

            if ble_key == KEY_POWER and payload:
                parsed["battery"] = int(payload[0])
            elif ble_key == KEY_ACTIVITY and len(payload) >= 16:
                for i in range(0, len(payload) - 15, 16):
                    ts, _ = struct.unpack(">IB", payload[i : i + 5])
                    steps = int.from_bytes(payload[i + 5 : i + 8], "big")
                    cal_raw, dist_raw = struct.unpack(">II", payload[i + 8 : i + 16])
                    dt = _sma_ts_to_local_dt(ts)
                    if 2024 <= dt.year <= 2035 and 0 <= steps < 200000:
                        dk = dt.strftime("%Y-%m-%d")
                        kcal = round(cal_raw / 10000.0, 1) if cal_raw > 100000 else (round(cal_raw / 1000.0, 1) if cal_raw > 0 else round(steps * 0.045, 1))
                        dist_km = round(dist_raw / 1000.0, 2) if dist_raw > 0 else round(steps * 0.00076, 2)
                        parsed["step_events"].append((dt.strftime("%Y-%m-%d %H:%M:%S"), dk, steps))
                        prev = parsed["steps_by_date"].get(dk)
                        if not prev or steps >= prev["steps"]:
                            parsed["steps_by_date"][dk] = {"steps": steps, "kcal": kcal, "dist_km": dist_km}
            elif ble_key == KEY_HEART_RATE and len(payload) >= 6:
                for i in range(0, len(payload) - 5, 6):
                    ts, bpm, _ = struct.unpack(">IBB", payload[i : i + 6])
                    dt = _sma_ts_to_local_dt(ts)
                    if 2024 <= dt.year <= 2035 and 35 <= bpm <= 220:
                        parsed["hr"].append((dt.strftime("%Y-%m-%d %H:%M:%S"), int(bpm)))
            elif ble_key == KEY_BLOOD_PRESSURE and len(payload) >= 6:
                for i in range(0, len(payload) - 5, 6):
                    ts, sys_v, dia_v = struct.unpack(">IBB", payload[i : i + 6])
                    dt = _sma_ts_to_local_dt(ts)
                    if 2024 <= dt.year <= 2035 and 60 <= sys_v <= 240 and 40 <= dia_v <= 150:
                        parsed["bp"].append((dt.strftime("%Y-%m-%d %H:%M:%S"), int(sys_v), int(dia_v)))
            elif ble_key == KEY_SLEEP and len(payload) >= 7:
                for i in range(0, len(payload) - 6, 7):
                    ts, mode, soft, strong = struct.unpack(">IBBB", payload[i : i + 7])
                    dt = _sma_ts_to_local_dt(ts)
                    if 2024 <= dt.year <= 2035:
                        parsed["sleep"].append((dt, mode, soft, strong))
            elif ble_key == KEY_BLOOD_OXYGEN and len(payload) >= 5:
                for i in range(0, len(payload) - 4, 5):
                    ts, val = struct.unpack(">IB", payload[i : i + 5])
                    dt = _sma_ts_to_local_dt(ts)
                    if 2024 <= dt.year <= 2035 and 70 <= val <= 100:
                        parsed["spo2"].append((dt.strftime("%Y-%m-%d %H:%M:%S"), int(val)))
            elif ble_key in (KEY_WORKOUT, KEY_WORKOUT2) and len(payload) >= 38:
                if ble_key == KEY_WORKOUT2 and len(payload) % 128 == 0:
                    stride = 128
                elif len(payload) % 48 == 0:
                    stride = 48
                elif len(payload) % 38 == 0:
                    stride = 38
                else:
                    stride = 128 if (ble_key == KEY_WORKOUT2 and len(payload) >= 128) else 38
                for i in range(0, len(payload) - 37, stride):
                    st_ts, en_ts, dur_s = struct.unpack(">IIH", payload[i : i + 10])
                    mode = payload[i + 15]
                    w_steps, w_dist, w_cal = struct.unpack(">III", payload[i + 16 : i + 28])
                    avg_bpm = payload[i + 36]
                    dt_s = _sma_ts_to_local_dt(st_ts)
                    dt_e = _sma_ts_to_local_dt(en_ts)
                    if 2024 <= dt_s.year <= 2035 and dur_s > 0:
                        ex_name = WORKOUT_MODES.get(mode, f"Watch Workout ({mode})")
                        kcal = round(w_cal / 1000.0, 1) if w_cal > 1000 else float(w_cal)
                        dist_km = round(w_dist / 1000.0, 2)
                        dur_min = round(dur_s / 60.0, 1)
                        parsed["workouts"].append({
                            "date_str": dt_s.strftime("%Y-%m-%d"),
                            "exercise_type": ex_name,
                            "start_time": dt_s.strftime("%H:%M"),
                            "end_time": dt_e.strftime("%H:%M"),
                            "duration_min": dur_min,
                            "calories": kcal,
                            "steps": int(w_steps),
                            "distance_km": dist_km,
                            "avg_bpm": int(avg_bpm),
                        })

    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        intro = await bus.introspect("org.bluez", "/")
        obj_mgr = bus.get_proxy_object("org.bluez", "/", intro).get_interface("org.freedesktop.DBus.ObjectManager")

        def find_chars(objs):
            w_p = n_p = None
            for path, ifaces in objs.items():
                if path.startswith(dev_prefix) and "org.bluez.GattCharacteristic1" in ifaces:
                    u = ifaces["org.bluez.GattCharacteristic1"]["UUID"].value.lower()
                    if u == WRITE_CHAR_UUID:
                        w_p = path
                    elif u == NOTIFY_CHAR_UUID:
                        n_p = path
            return w_p, n_p

        write_path, notify_path = find_chars(await obj_mgr.call_get_managed_objects())
        if not write_path or not notify_path:
            on_log("Scanning LE for PA90 watch...")
            await asyncio.create_subprocess_exec(
                "bluetoothctl", "--timeout", "10", "scan", "le",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
            )
            await asyncio.sleep(3.5)
            subprocess.run(["bluetoothctl", "trust", mac], stdout=subprocess.DEVNULL)
            subprocess.run(["bluetoothctl", "connect", mac], stdout=subprocess.DEVNULL)
            await asyncio.sleep(2.5)
            write_path, notify_path = find_chars(await obj_mgr.call_get_managed_objects())

        if not write_path or not notify_path:
            return "PA90 not found — wake watch screen and ensure phone Bluetooth is off."

        write_char = bus.get_proxy_object("org.bluez", write_path, await bus.introspect("org.bluez", write_path)).get_interface("org.bluez.GattCharacteristic1")
        notify_proxy = bus.get_proxy_object("org.bluez", notify_path, await bus.introspect("org.bluez", notify_path))
        notify_char = notify_proxy.get_interface("org.bluez.GattCharacteristic1")
        notify_props = notify_proxy.get_interface("org.freedesktop.DBus.Properties")

        notify_props.on_properties_changed(lambda _i, ch, _inv: handle_rx(bytes(ch["Value"].value)) if "Value" in ch else None)
        await notify_char.call_start_notify()
        await asyncio.sleep(0.25)

        async def send_pkt(pkt: bytes):
            for i in range(0, len(pkt), 20):
                await write_char.call_write_value(pkt[i : i + 20], {"type": Variant("s", "command")})
                await asyncio.sleep(0.025)

        async def flush_acks():
            while ack_queue:
                await send_pkt(ack_queue.pop(0))
                await asyncio.sleep(0.08)

        got_any_rx = False
        orig_handle = handle_rx
        def tracked_rx(chunk: bytes):
            nonlocal got_any_rx
            got_any_rx = True
            orig_handle(chunk)
        notify_props.on_properties_changed(lambda _i, ch, _inv: tracked_rx(bytes(ch["Value"].value)) if "Value" in ch else None)

        await send_pkt(_build_packet(KEY_SESSION, FLAG_UPDATE, struct.pack(">I", DEVICE_ID)))
        await asyncio.sleep(0.9)
        await flush_acks()

        if not got_any_rx:
            on_log("Re-establishing PA90 session handshake...")
            await send_pkt(_build_packet(KEY_IDENTITY, FLAG_CREATE, struct.pack(">I", DEVICE_ID)))
            await asyncio.sleep(1.5)
            await flush_acks()
            await send_pkt(_build_packet(KEY_SESSION, FLAG_UPDATE, struct.pack(">I", DEVICE_ID)))
            await asyncio.sleep(0.9)
            await flush_acks()

        now = datetime.datetime.now()
        t_bytes = bytes([now.year - 2000, now.month, now.day, now.hour, now.minute, now.second])
        await send_pkt(_build_packet(KEY_TIME, FLAG_UPDATE, t_bytes))
        await asyncio.sleep(0.4)
        await flush_acks()

        last_rx_time = 0.0
        prev_tracked = tracked_rx
        def timed_rx(chunk: bytes):
            nonlocal last_rx_time
            last_rx_time = asyncio.get_running_loop().time()
            prev_tracked(chunk)
        notify_props.on_properties_changed(lambda _i, ch, _inv: timed_rx(bytes(ch["Value"].value)) if "Value" in ch else None)

        for key in (KEY_POWER, KEY_ACTIVITY, KEY_HEART_RATE, KEY_BLOOD_PRESSURE, KEY_SLEEP, KEY_BLOOD_OXYGEN, KEY_WORKOUT, KEY_WORKOUT2):
            last_rx_time = asyncio.get_running_loop().time()
            await send_pkt(_build_packet(key, FLAG_READ))
            deadline = last_rx_time + 4.0
            while asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.15)
                if not rx_buf and (asyncio.get_running_loop().time() - last_rx_time) >= 0.45:
                    break
            await flush_acks()

        await notify_char.call_stop_notify()
    finally:
        bus.disconnect()

    now_iso = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today_k = datetime.date.today().strftime("%Y-%m-%d")
    notes = []
    if parsed["battery"] is not None:
        notes.append(f"Bat {parsed['battery']}%")

    with get_conn() as c:
        for dk, it in sorted(parsed["steps_by_date"].items()):
            c.execute(
                "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(date_str) DO UPDATE SET steps=MAX(daily_activity.steps, excluded.steps), "
                "kcal_burned=MAX(daily_activity.kcal_burned, excluded.kcal_burned), "
                "dist_km=MAX(daily_activity.dist_km, excluded.dist_km), updated_at=excluded.updated_at",
                (dk, it["steps"], it["kcal"], it["dist_km"], now_iso),
            )
        prev_by_day = {}
        for ts_s, dk, cum_st in sorted(parsed["step_events"]):
            prev_st = prev_by_day.get(dk, 0)
            delta = cum_st - prev_st
            prev_by_day[dk] = cum_st
            if delta > 0 and not c.execute("SELECT 1 FROM steps_log WHERE substr(timestamp,1,16)=? AND steps=?", (ts_s[:16], delta)).fetchone():
                c.execute(
                    "INSERT INTO steps_log (timestamp, steps, dist_km, kcal_burned, source) VALUES (?, ?, ?, ?, 'PA90 BLE')",
                    (ts_s, delta, round(delta * 0.00076, 2), round(delta * 0.045, 1)),
                )
        if today_k in parsed["steps_by_date"]:
            notes.append(f"{parsed['steps_by_date'][today_k]['steps']:,} steps")

        for ts_s, bpm in parsed["hr"]:
            if not c.execute("SELECT 1 FROM vitals_log WHERE timestamp=? AND metric_type='Heart Rate'", (ts_s,)).fetchone():
                c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Heart Rate', ?, 'PA90 BLE')", (ts_s, float(bpm)))
        if parsed["hr"]:
            notes.append(f"HR {parsed['hr'][-1][1]} bpm ({len(parsed['hr'])} pts)")

        for ts_s, sv, dv in parsed["bp"]:
            if not c.execute("SELECT 1 FROM blood_pressure WHERE timestamp=? AND systolic=? AND diastolic=?", (ts_s, sv, dv)).fetchone():
                c.execute("INSERT INTO blood_pressure (timestamp, systolic, diastolic, context, source) VALUES (?, ?, ?, 'At Rest', 'PA90 BLE')", (ts_s, sv, dv))
        if parsed["bp"]:
            notes.append(f"BP {parsed['bp'][-1][1]}/{parsed['bp'][-1][2]}")

        for ts_s, val in parsed["spo2"]:
            if not c.execute("SELECT 1 FROM vitals_log WHERE timestamp=? AND metric_type='SpO2'", (ts_s,)).fetchone():
                c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'PA90 BLE')", (ts_s, float(val)))
        if parsed["spo2"]:
            notes.append(f"SpO2 {parsed['spo2'][-1][1]}%")

        if parsed["sleep"]:
            nights = {}
            for dt_ev, m_code, sf, st in sorted(parsed["sleep"], key=lambda x: x[0]):
                wake_day = (dt_ev + datetime.timedelta(hours=6)).strftime("%Y-%m-%d")
                nights.setdefault(wake_day, []).append((dt_ev, m_code, sf, st))
            for dk, evs in sorted(nights.items()):
                sum_modes = {m: ((sf << 8) + st) for _dt, m, sf, st in evs if m in (4, 5, 6, 7)}
                if 4 in sum_modes and sum_modes[4] > 0:
                    hrs = round(sum_modes[4] / 60.0, 2)
                    deep_h = round(sum_modes.get(5, 0) / 60.0, 2)
                    light_h = round(sum_modes.get(6, 0) / 60.0, 2)
                    awake_h = round(sum_modes.get(7, 0) / 60.0, 2)
                    rem_h = round(max(0.0, hrs - deep_h - light_h), 2)
                    s_start, s_end = evs[0][0], evs[-1][0]
                elif len(evs) >= 2:
                    s_start, s_end = evs[0][0], evs[-1][0]
                    total_sec = (s_end - s_start).total_seconds()
                    hrs = round(total_sec / 3600.0, 2)
                    if not (0.5 <= hrs <= 16.0):
                        continue
                    stage_sec = {1: 0.0, 2: 0.0, 9: 0.0, 3: 0.0}
                    for idx_e in range(len(evs) - 1):
                        dt_a, mode_a, _, _ = evs[idx_e]
                        dt_b, _, _, _ = evs[idx_e + 1]
                        seg_s = max(0.0, (dt_b - dt_a).total_seconds())
                        if mode_a == 17:
                            stage_sec[2] += seg_s
                        elif mode_a in stage_sec:
                            stage_sec[mode_a] += seg_s
                    deep_h = round(stage_sec[1] / 3600.0, 2)
                    light_h = round(stage_sec[2] / 3600.0, 2)
                    rem_h = round(stage_sec[9] / 3600.0, 2)
                    awake_h = round(max(0.0, (total_sec - (stage_sec[1] + stage_sec[2] + stage_sec[9])) / 3600.0), 2)
                else:
                    continue

                if 0.5 <= hrs <= 16.0:
                    qual = "Excellent" if (hrs >= 7.5 and deep_h >= 1.2) else ("Good" if hrs >= 6.0 else "Fair")
                    c.execute(
                        "INSERT INTO sleep_log (date_str, sleep_hrs, bed_time, wake_time, quality, deep_hrs, light_hrs, rem_hrs, awake_hrs, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, bed_time=excluded.bed_time, "
                        "wake_time=excluded.wake_time, quality=excluded.quality, deep_hrs=excluded.deep_hrs, "
                        "light_hrs=excluded.light_hrs, rem_hrs=excluded.rem_hrs, awake_hrs=excluded.awake_hrs, updated_at=excluded.updated_at",
                        (dk, hrs, s_start.strftime("%H:%M"), s_end.strftime("%H:%M"), qual, deep_h, light_h, rem_h, awake_h, now_iso),
                    )
                    c.execute(
                        "CREATE TABLE IF NOT EXISTS sleep_segments ("
                        "id INTEGER PRIMARY KEY AUTOINCREMENT, date_str TEXT NOT NULL, start_ts TEXT NOT NULL, end_ts TEXT NOT NULL, stage TEXT NOT NULL)"
                    )
                    if len(evs) >= 2:
                        c.execute("DELETE FROM sleep_segments WHERE date_str=?", (dk,))
                        stage_names = {1: "Deep Sleep", 2: "Light Sleep", 17: "Light Sleep", 9: "REM", 3: "Wide Awake"}
                        for idx_e in range(len(evs) - 1):
                            dt_a, mode_a, _, _ = evs[idx_e]
                            dt_b, _, _, _ = evs[idx_e + 1]
                            if dt_b > dt_a and mode_a in stage_names:
                                c.execute(
                                    "INSERT INTO sleep_segments (date_str, start_ts, end_ts, stage) VALUES (?, ?, ?, ?)",
                                    (dk, dt_a.strftime("%Y-%m-%d %H:%M:%S"), dt_b.strftime("%Y-%m-%d %H:%M:%S"), stage_names[mode_a]),
                                )
                    if dk == today_k:
                        notes.append(f"Sleep {hrs}h (Deep {deep_h}h, Light {light_h}h, REM {rem_h}h)")

        for w in parsed["workouts"]:
            exists = c.execute(
                "SELECT 1 FROM workouts_log WHERE date_str=? AND start_time=? AND exercise_type=?",
                (w["date_str"], w["start_time"], w["exercise_type"]),
            ).fetchone()
            if not exists:
                c.execute(
                    "INSERT INTO workouts_log (date_str, exercise_type, start_time, end_time, duration_min, calories, steps, distance_km) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (w["date_str"], w["exercise_type"], w["start_time"], w["end_time"], w["duration_min"], w["calories"], w["steps"], w["distance_km"]),
                )
            if 35 <= w["avg_bpm"] <= 220:
                w_ts = f"{w['date_str']} {w['end_time']}:00"
                if not c.execute("SELECT 1 FROM vitals_log WHERE timestamp=? AND metric_type='Heart Rate'", (w_ts,)).fetchone():
                    c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Heart Rate', ?, 'PA90 Workout')", (w_ts, float(w["avg_bpm"])))
        if parsed["workouts"]:
            notes.append(f"{len(parsed['workouts'])} workout(s)")

    return "PA90 Synced -> " + " | ".join(notes) if notes else "PA90 connected — up to date."

def sync_pa90_async(on_log):
    def _runner():
        try:
            msg = asyncio.run(_sync_pa90_ble(PA90_DEFAULT_MAC, on_log))
            on_log(msg)
        except Exception as e:
            on_log(f"PA90 sync error: {e}")
    threading.Thread(target=_runner, daemon=True).start()
