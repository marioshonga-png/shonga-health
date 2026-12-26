import os, json, time, struct, asyncio, datetime, threading, urllib.request, urllib.parse
from bleak import BleakScanner, BleakClient
from dbus_fast.aio import MessageBus
from dbus_fast import BusType, Message, Variant

async def _force_le_connect():
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    for m, s, b in [("StopDiscovery", "", []), ("RemoveDevice", "o", [f"/org/bluez/hci0/dev_{WATCH_MAC.replace(':', '_')}"])]:
        try:
            await bus.call(Message(destination="org.bluez", path="/org/bluez/hci0", interface="org.bluez.Adapter1", member=m, signature=s, body=b))
        except Exception:
            pass
    await bus.call(Message(destination="org.bluez", path="/org/bluez/hci0", interface="org.bluez.Adapter1", member="ConnectDevice", signature="a{sv}", body=[{"Address": Variant("s", WATCH_MAC), "AddressType": Variant("s", "public")}]))

from shonga_health.database import get_conn

WATCH_MAC = "C0:09:DE:B7:46:67"
NUS_WRITE_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_NOTIFY_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
BP_MEAS_UUID = "00002a35-0000-1000-8000-00805f9b34fb"
STRAVA_CFG = os.path.expanduser("~/.config/shonga-health/strava.json")

def crc16_arc(data: bytes) -> int:
    crc = 0x0000
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return crc

def build_pa90_cmd(body: bytes) -> bytes:
    ln = len(body)
    crc = crc16_arc(body)
    return bytes([0xAB, 0x01, (ln >> 8) & 0xFF, ln & 0xFF, (crc >> 8) & 0xFF, crc & 0xFF]) + body

def _parse_pa90_frame(pkt: bytes, parsed: dict):
    if len(pkt) < 9 or not pkt.startswith(b"\xab\x11"):
        return
    blen = int.from_bytes(pkt[2:4], "big")
    body = pkt[6:6 + blen] if len(pkt) >= 6 + blen else pkt[6:]
    if len(body) < 3:
        return
    grp, key, sub = body[0], body[1], body[2]
    payload = body[3:]

    if grp == 0x02 and key == 0x03 and sub == 0x10 and len(payload) >= 1:
        if 1 <= payload[0] <= 100:
            parsed["battery"] = payload[0]

    elif grp == 0x05 and key == 0x02 and sub == 0x10 and len(payload) >= 16:
        d_act = parsed.setdefault("daily_activity", {})
        pos = 0
        while pos + 16 <= len(payload):
            if payload[pos] != 0x32:
                pos += 1
                continue
            rec = payload[pos:pos + 16]
            rdt = datetime.datetime.utcfromtimestamp(int.from_bytes(rec[0:4], "big") + 946684800)
            st = int.from_bytes(rec[4:8], "big")
            cal = round(int.from_bytes(rec[8:12], "big") / 1000.0, 1)
            dst = round(int.from_bytes(rec[12:16], "big") / 1000000.0, 2)
            if 0 <= st <= 65000 and 2024 <= rdt.year <= 2030:
                dk = rdt.date().isoformat()
                if dk not in d_act or st >= d_act[dk]["steps"]:
                    d_act[dk] = {"steps": st, "kcal": cal, "dist_km": dst}
            pos += 16

    elif grp == 0x05 and key == 0x03 and sub == 0x10 and len(payload) >= 6:
        rec = payload[(len(payload) // 6 - 1) * 6:]
        if 35 <= rec[4] <= 220:
            parsed["hr"] = rec[4]

    elif grp == 0x05 and key == 0x05 and sub == 0x10 and len(payload) >= 14:
        d_sl = parsed.setdefault("daily_sleep", {})
        cur_start, pos = None, 0
        while pos + 7 <= len(payload):
            if payload[pos] != 0x32:
                pos += 1
                continue
            ts_sec = int.from_bytes(payload[pos:pos + 4], "big") + 946684800
            stage = payload[pos + 4]
            if stage == 0x11:
                cur_start = ts_sec
            elif stage == 0x22 and cur_start is not None and ts_sec > cur_start:
                hrs = round((ts_sec - cur_start) / 3600.0, 2)
                wdt = datetime.datetime.utcfromtimestamp(ts_sec)
                if 0.5 <= hrs <= 16.0 and 2024 <= wdt.year <= 2030:
                    d_sl[wdt.date().isoformat()] = hrs
                cur_start = None
            pos += 7

    elif grp == 0x05 and key in (0x0e, 0x09) and sub == 0x10 and len(payload) >= 5:
        step = 6 if (len(payload) % 6 == 0 and len(payload) >= 6) else 5
        rec = payload[(len(payload) // step - 1) * step:]
        if 80 <= rec[4] <= 100:
            parsed["spo2"] = rec[4]
async def _run_pa90_sync():
    parsed, rx_buf = {}, bytearray()
    await _force_le_connect()
    async with BleakClient(WATCH_MAC, timeout=15.0) as client:
        def on_notify(_, data):
            nonlocal rx_buf
            ch = bytes(data)
            if ch.startswith(b"\xab\x11"):
                if rx_buf: _parse_pa90_frame(bytes(rx_buf), parsed)
                rx_buf = bytearray(ch)
            else:
                rx_buf.extend(ch)
            if len(rx_buf) >= 6 and rx_buf.startswith(b"\xab\x11"):
                exp = 6 + int.from_bytes(rx_buf[2:4], "big")
                if len(rx_buf) >= exp:
                    _parse_pa90_frame(bytes(rx_buf[:exp]), parsed)
                    rx_buf = rx_buf[exp:]

        await client.start_notify(NUS_NOTIFY_UUID, on_notify)
        now = datetime.datetime.now()
        tb = bytes([0x00, now.year - 2000, now.month, now.day, now.hour, now.minute, now.second])
        for pkt in [
            bytes.fromhex("ab010007b1b2030220ffffffff"),
            bytes.fromhex("ab010004bea102020008"),
            build_pa90_cmd(b"\x02\x01" + tb),
            bytes.fromhex("ab010003fca0020310"),
            bytes.fromhex("ab010003ad10050210"),
            bytes.fromhex("ab0100033d11050310"),
            bytes.fromhex("ab0100039d12050510"),
            bytes.fromhex("ab010003ad15050e10"),
        ]:
            await client.write_gatt_char(NUS_WRITE_UUID, pkt, response=False)
            await asyncio.sleep(0.32)
        await asyncio.sleep(1.2)
        if rx_buf: _parse_pa90_frame(bytes(rx_buf), parsed)
        await client.stop_notify(NUS_NOTIFY_UUID)

    now_iso = datetime.datetime.now().isoformat()
    today_k = datetime.date.today().isoformat()
    bat = parsed.get("battery", 0)
    with get_conn() as c:
        for dk, it in sorted(parsed.get("daily_activity", {}).items()):
            c.execute(
                "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, battery, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(date_str) DO UPDATE SET "
                "steps=MAX(daily_activity.steps, excluded.steps), kcal_burned=MAX(daily_activity.kcal_burned, excluded.kcal_burned), dist_km=MAX(daily_activity.dist_km, excluded.dist_km), battery=excluded.battery, updated_at=excluded.updated_at",
                (dk, it["steps"], it["kcal"], it["dist_km"], bat, now_iso),
            )
        for dk, hrs in sorted(parsed.get("daily_sleep", {}).items()):
            c.execute(
                "INSERT INTO sleep_log (date_str, sleep_hrs, quality, updated_at) VALUES (?, ?, 'Good', ?) "
                "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, updated_at=excluded.updated_at",
                (dk, hrs, now_iso),
            )
        if "hr" in parsed:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'HR', ?, 'PA90')", (now_iso, parsed["hr"]))
        if "spo2" in parsed:
            c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'PA90')", (now_iso, parsed["spo2"]))

    d_act = parsed.get("daily_activity", {})
    d_sl = parsed.get("daily_sleep", {})
    parts = []
    if today_k in d_act: parts.append(f"Steps: {d_act[today_k]['steps']:,} ({d_act[today_k]['kcal']} kcal)")
    if today_k in d_sl: parts.append(f"Sleep: {d_sl[today_k]}h")
    if "hr" in parsed: parts.append(f"HR: {parsed['hr']} bpm")
    if "spo2" in parsed: parts.append(f"SpO2: {parsed['spo2']}%")
    if bat: parts.append(f"Bat: {bat}%")
    return "Synced PA90 -> " + " | ".join(parts) if parts else "PA90 connected (no new data)"

def _decode_sfloat(b):
    v = struct.unpack("<H", b)[0]
    m = v & 0x0FFF
    if m >= 0x0800: m -= 0x1000
    e = (v >> 12) & 0x0F
    if e >= 0x08: e -= 0x10
    return round(m * (10 ** e), 1)

async def _run_bm54_sync(context_label: str):
    devs = await BleakScanner.discover(timeout=7.0)
    target = next((d for d in devs if any(k in (d.name or "").upper() for k in ("BM54", "BM 54", "BEURER"))), None)
    if not target:
        return "Beurer BM 54 not found. Wake monitor and disconnect from phone."
    recs = []
    def on_ind(_, data: bytearray):
        flags = data[0]
        sys_v, dia_v = _decode_sfloat(data[1:3]), _decode_sfloat(data[3:5])
        if flags & 0x01:
            sys_v *= 7.50062
            dia_v *= 7.50062
        idx, ts = 7, datetime.datetime.now()
        if (flags & 0x02) and len(data) >= 14:
            yr = struct.unpack("<H", data[7:9])[0]
            try: ts = datetime.datetime(yr, data[9], data[10], data[11], data[12], data[13])
            except ValueError: pass
            idx = 14
        pulse = int(round(_decode_sfloat(data[idx:idx + 2]))) if ((flags & 0x04) and len(data) >= idx + 2) else None
        recs.append((ts.isoformat(), int(round(sys_v)), int(round(dia_v)), pulse))

    async with BleakClient(target.address, timeout=15.0) as client:
        await client.start_notify(BP_MEAS_UUID, on_ind)
        await asyncio.sleep(5.0)
        try: await client.stop_notify(BP_MEAS_UUID)
        except Exception: pass
    if not recs:
        return "Connected to BM 54, no stored readings transmitted."
    with get_conn() as c:
        for ts_s, sv, dv, pv in recs:
            exists = c.execute("SELECT 1 FROM blood_pressure WHERE substr(timestamp,1,16)=? AND systolic=? AND diastolic=?", (ts_s[:16], sv, dv)).fetchone()
            if not exists:
                c.execute("INSERT INTO blood_pressure (timestamp, systolic, diastolic, pulse, context, source) VALUES (?, ?, ?, ?, ?, 'Beurer BM 54')", (ts_s, sv, dv, pv, context_label))
    last = recs[-1]
    return f"BM 54 synced {len(recs)} reading(s) — Latest: {last[1]}/{last[2]} mmHg ({context_label})"

def sync_pa90_async(cb):
    def _w():
        try: msg = asyncio.run(_run_pa90_sync())
        except Exception as e: msg = f"PA90 sync error: {e}"
        cb(msg)
    threading.Thread(target=_w, daemon=True).start()

def sync_bm54_async(context_label, cb):
    def _w():
        try: msg = asyncio.run(_run_bm54_sync(context_label))
        except Exception as e: msg = f"BM 54 error: {e}"
        cb(msg)
    threading.Thread(target=_w, daemon=True).start()


def _load_or_init_strava_cfg():
    os.makedirs(os.path.dirname(STRAVA_CFG), exist_ok=True)
    if not os.path.isfile(STRAVA_CFG):
        with open(STRAVA_CFG, "w") as f:
            json.dump({
                "client_id": "YOUR_STRAVA_CLIENT_ID",
                "client_secret": "YOUR_STRAVA_CLIENT_SECRET",
                "refresh_token": "YOUR_STRAVA_REFRESH_TOKEN",
                "access_token": "",
                "expires_at": 0
            }, f, indent=2)
    with open(STRAVA_CFG, "r") as f:
        return json.load(f)

def _run_strava_sync():
    cfg = _load_or_init_strava_cfg()
    cid = str(cfg.get("client_id", "")).strip()
    csec = str(cfg.get("client_secret", "")).strip()
    rtok = str(cfg.get("refresh_token", "")).strip()
    if not cid or "YOUR_STRAVA" in cid or not csec or not rtok:
        return f"Add Strava API keys to {STRAVA_CFG}"

    now_ts = int(time.time())
    token = cfg.get("access_token", "")
    if not token or int(cfg.get("expires_at", 0)) <= now_ts + 60:
        body = urllib.parse.urlencode({
            "client_id": cid, "client_secret": csec,
            "refresh_token": rtok, "grant_type": "refresh_token"
        }).encode("utf-8")
        req = urllib.request.Request("https://strava.com", data=body, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            td = json.loads(resp.read().decode("utf-8"))
        token = cfg["access_token"] = td["access_token"]
        cfg["refresh_token"] = td.get("refresh_token", rtok)
        cfg["expires_at"] = td.get("expires_at", now_ts + 3600)
        with open(STRAVA_CFG, "w") as f:
            json.dump(cfg, f, indent=2)

    req = urllib.request.Request(
        "https://strava.com",
        headers={"Authorization": f"Bearer {token}"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        acts = json.loads(resp.read().decode("utf-8"))

    added, new_kcal = 0, 0.0
    with get_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS strava_activities (
            strava_id TEXT PRIMARY KEY, date_str TEXT, name TEXT,
            sport TEXT, dist_km REAL, duration_min REAL, kcal REAL
        )""")
        for act in reversed(acts):
            sid = str(act.get("id", ""))
            if not sid or c.execute("SELECT 1 FROM strava_activities WHERE strava_id=?", (sid,)).fetchone():
                continue
            dt_s = str(act.get("start_date_local") or act.get("start_date") or datetime.date.today().isoformat())
            d_key = dt_s[:10]
            dist_km = round(float(act.get("distance", 0.0)) / 1000.0, 2)
            mins = round(float(act.get("moving_time", 0.0)) / 60.0, 1)
            kcal = round(float(act.get("calories") or act.get("kilojoules") or (dist_km * 62.0)), 1)
            sport = str(act.get("sport_type") or act.get("type") or "Workout")
            name = str(act.get("name") or sport)

            c.execute("INSERT INTO strava_activities VALUES (?, ?, ?, ?, ?, ?, ?)", (sid, d_key, name, sport, dist_km, mins, kcal))
            c.execute(
                "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, 0, ?, ?, ?) "
                "ON CONFLICT(date_str) DO UPDATE SET kcal_burned=daily_activity.kcal_burned+excluded.kcal_burned, "
                "dist_km=daily_activity.dist_km+excluded.dist_km, updated_at=excluded.updated_at",
                (d_key, kcal, dist_km, datetime.datetime.now().isoformat())
            )
            if act.get("average_heartrate"):
                c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'HR', ?, 'Strava')",
                          (dt_s.rstrip("Z"), round(float(act["average_heartrate"]))))
            added += 1
            new_kcal += kcal

    return f"Strava synced {added} new workout(s) (+{new_kcal:.0f} kcal)!" if added else "Strava up to date (no new workouts)."

def sync_strava_async(cb):
    def _w():
        try: msg = _run_strava_sync()
        except Exception as e: msg = f"Strava sync: {e}"
        cb(msg)
    threading.Thread(target=_w, daemon=True).start()
