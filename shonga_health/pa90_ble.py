import datetime, threading, subprocess, re, time, os, select
from shonga_health.database import get_conn

PA90_DEFAULT_MAC = "C0:09:DE:B7:46:67"

def _crc16_sma(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF

def _pack_sma_v3(payload: bytes) -> str:
    crc = _crc16_sma(payload)
    hdr = bytes([
        0xAB, 0x01,
        (len(payload) >> 8) & 0xFF, len(payload) & 0xFF,
        (crc >> 8) & 0xFF, crc & 0xFF,
    ])
    return (hdr + payload).hex()

def _pack_sma_ack(payload: bytes) -> str:
    crc = _crc16_sma(payload)
    hdr = bytes([
        0xAB, 0x11,
        (len(payload) >> 8) & 0xFF, len(payload) & 0xFF,
        (crc >> 8) & 0xFF, crc & 0xFF,
    ])
    return (hdr + payload).hex()

def _build_init_sequence() -> list[str]:
    now = datetime.datetime.now()
    y_off = max(0, now.year - 2000)
    time_payload = bytes([0x02, 0x01, 0x00, y_off, now.month, now.day, now.hour, now.minute, now.second])
    return [
        "ab010007b1b2030220ffffffff",        # Auth / Bind
        _pack_sma_ack(b"\x03\x01\x30"),    # 3-byte ACK for watch session-ready request
        "ab010004bea102020008",              # Session init
        _pack_sma_v3(time_payload),    # Time sync
        "ab010003fca0020310",          # Battery %
        "ab010003ad10050210",          # Activity / Steps records
        "ab0100033d11050310",          # Heart Rate records
        "ab0100030d13050410",          # Sleep records
        "ab0100039d12050510",          # Blood Pressure records
        "ab0100039d17050910",          # SpO2 records
    ]

def _parse_sma_stream(stream_bytes: bytes, on_log) -> dict:
    res = {
        "battery": None,
        "steps_by_date": {},
        "step_events": [],
        "hr_list": [],
        "bp_list": [],
        "spo2_list": [],
        "sleep_hrs": 0.0,
    }

    ascii_txt = stream_bytes.decode("latin-1", errors="ignore")
    ts_sp = re.findall(r"(\d{4})/(\d{2})/(\d{2})#(\d{2}):(\d{2}):\d{2}[^\n\x00]{0,120}?(?:sp|sample)=(\d+)", ascii_txt)
    for yy, mm, dd, hh, mi, sp_s in ts_sp:
        st_val = int(sp_s)
        if 0 < st_val < 200000:
            d_iso = f"{yy}-{mm}-{dd}"
            res["steps_by_date"][d_iso] = max(res["steps_by_date"].get(d_iso, 0), st_val)
            res["step_events"].append((d_iso, f"{hh}:{mi}", st_val))

    if not res["steps_by_date"]:
        sp_only = [int(x) for x in re.findall(r"(?:sp|sample)=(\d+)", ascii_txt) if 0 < int(x) < 200000]
        if sp_only:
            today_iso = datetime.date.today().strftime("%Y-%m-%d")
            res["steps_by_date"][today_iso] = max(sp_only)

    i = 0
    n = len(stream_bytes)
    while i + 6 <= n:
        if stream_bytes[i] == 0xAB and stream_bytes[i + 1] == 0x11:
            plen = (stream_bytes[i + 2] << 8) | stream_bytes[i + 3]
            frame_end = min(n, i + 6 + plen)
            payload = stream_bytes[i + 6 : frame_end]
            if len(payload) >= 3:
                cat, cmd, sub = payload[0], payload[1], payload[2]
                data = payload[3:]
                if cat == 0x03 and cmd == 0x02 and sub == 0x20 and len(data) >= 1:
                    on_log(f"PA90 Auth: {'OK (0x00)' if data[0] == 0 else hex(data[0])}")
                elif cat == 0x02 and cmd == 0x03 and sub == 0x10 and len(data) >= 1:
                    res["battery"] = int(data[0])
                elif cat == 0x05 and cmd == 0x02 and sub == 0x10 and len(data) >= 8:
                    tot_st = 0
                    for off in range(0, len(data) - 7, 8):
                        st_c = int.from_bytes(data[off + 6 : off + 8], "big")
                        if 0 < st_c < 65000:
                            tot_st += st_c
                    if tot_st > 0:
                        today_iso = datetime.date.today().strftime("%Y-%m-%d")
                        res["steps_by_date"][today_iso] = max(res["steps_by_date"].get(today_iso, 0), tot_st)
                elif cat == 0x05 and cmd == 0x03 and sub == 0x10 and len(data) >= 5:
                    for off in range(0, len(data) - 4, 5):
                        bpm = data[off + 4]
                        if 35 <= bpm <= 220:
                            res["hr_list"].append(int(bpm))
                elif cat == 0x05 and cmd == 0x04 and sub == 0x10 and len(data) >= 6:
                    slp_m = 0
                    for off in range(0, len(data) - 5, 6):
                        if data[off + 4] in (1, 2, 3) and 0 < data[off + 5] <= 240:
                            slp_m += data[off + 5]
                    if slp_m >= 60:
                        res["sleep_hrs"] = round(slp_m / 60.0, 2)
                elif cat == 0x05 and cmd == 0x05 and sub == 0x10 and len(data) >= 6:
                    for off in range(0, len(data) - 5, 6):
                        sv, dv = data[off + 4], data[off + 5]
                        if 60 <= sv <= 240 and 40 <= dv <= 150:
                            res["bp_list"].append((int(sv), int(dv)))
                elif cat == 0x05 and cmd == 0x09 and sub == 0x10 and len(data) >= 5:
                    for off in range(0, len(data) - 4, 5):
                        sp = data[off + 4]
                        if 70 <= sp <= 100:
                            res["spo2_list"].append(int(sp))
            i = max(i + 1, frame_end)
        else:
            i += 1
    return res
def _run_gatttool_sync(mac: str, on_log) -> bytes:
    on_log(f"Connecting to Polaroid Boost PA90 [{mac}] with SmartV3 Pro handshake...")
    gt = subprocess.Popen(
        ["gatttool", "-t", "public", "-b", mac, "-I"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    fd = gt.stdout.fileno()
    raw_stream = bytearray()
    pkt_count = 0

    def _send_and_drain(cmd: str, wait_s: float) -> list[bytes]:
        nonlocal pkt_count
        gt.stdin.write((cmd + "\n").encode())
        gt.stdin.flush()
        end_t = time.time() + wait_s
        batch = []
        while time.time() < end_t:
            r, _, _ = select.select([fd], [], [], 0.08)
            if r:
                chunk_txt = os.read(fd, 8192).decode(errors="ignore")
                for line in chunk_txt.splitlines():
                    if "Notification handle = 0x0008" in line:
                        vm = re.search(r"value:\s*([0-9a-fA-F\s]+)", line)
                        if vm:
                            b = bytes.fromhex(vm.group(1).strip())
                            raw_stream.extend(b)
                            batch.append(b)
                            pkt_count += 1
                            if pkt_count <= 8:
                                on_log(f"RX [0x0008]: {b[:20].hex(' ')}{' ...' if len(b) > 20 else ''}")
                            if len(b) >= 9 and b[0] == 0xAB and b[1] == 0x01:
                                p_len = (b[2] << 8) | b[3]
                                w_pay = b[6 : 6 + p_len]
                                if w_pay:
                                    ack_hex = _pack_sma_ack(w_pay[:3])
                                    gt.stdin.write(f"char-write-cmd 0x0006 {ack_hex}\n".encode())
                                    gt.stdin.flush()
        return batch

    try:
        _send_and_drain("connect", 4.0)
        _send_and_drain("mtu 247", 0.5)
        _send_and_drain("char-write-req 0x0009 0100", 0.5)
        for hx in _build_init_sequence():
            _send_and_drain(f"char-write-cmd 0x0006 {hx}", 0.55)

        # Drain all stored step-counter pages via 05 0b 10 (Read) + 05 0b 30 (ACK) loop
        for _page in range(15):
            got = _send_and_drain("char-write-cmd 0x0006 ab010003fd16050b10", 0.55)
            if not got or all(len(p) <= 9 for p in got):
                break
            _send_and_drain("char-write-cmd 0x0006 ab0100032517050b30", 0.25)

        _send_and_drain("disconnect", 0.5)
    finally:
        try:
            gt.kill()
        except Exception:
            pass

    if pkt_count > 8:
        on_log(f"Received {pkt_count} total notification frames ({len(raw_stream)} bytes).")
    return bytes(raw_stream)

def sync_pa90_async(on_log):
    def _runner():
        try:
            stream = _run_gatttool_sync(PA90_DEFAULT_MAC, on_log)
            if not stream:
                on_log("No RX frames received—ensure watch screen is awake and phone Bluetooth is off.")
                return
            parsed = _parse_sma_stream(stream, on_log)
            now_dt = datetime.datetime.now()
            d_str = now_dt.strftime("%Y-%m-%d")
            ts_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            notes = []
            if parsed["battery"] is not None:
                notes.append(f"Battery {parsed['battery']}%")

            with get_conn() as c:
                for dt_k, st_val in sorted(parsed["steps_by_date"].items()):
                    dk, kc = round(st_val * 0.00076, 2), round(st_val * 0.045, 1)
                    c.execute(
                        "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT(date_str) DO UPDATE SET steps=MAX(daily_activity.steps, excluded.steps), "
                        "kcal_burned=MAX(daily_activity.kcal_burned, excluded.kcal_burned), "
                        "dist_km=MAX(daily_activity.dist_km, excluded.dist_km), updated_at=excluded.updated_at",
                        (dt_k, st_val, kc, dk, ts_str)
                    )
                    notes.append(f"{dt_k}: {st_val:,} steps")

                prev_by_day = {}
                for dt_k, hm_s, cum_st in parsed["step_events"]:
                    prev_st = prev_by_day.get(dt_k, 0)
                    delta = cum_st - prev_st if prev_st > 0 else 0
                    prev_by_day[dt_k] = cum_st
                    if delta > 0:
                        ev_ts = f"{dt_k} {hm_s}:00"
                        if not c.execute("SELECT 1 FROM steps_log WHERE substr(timestamp,1,16)=? AND steps=?", (ev_ts[:16], delta)).fetchone():
                            c.execute(
                                "INSERT INTO steps_log (timestamp, steps, dist_km, kcal_burned, source) VALUES (?, ?, ?, ?, 'PA90 BLE')",
                                (ev_ts, delta, round(delta * 0.00076, 2), round(delta * 0.045, 1))
                            )

                for bpm in parsed["hr_list"][-5:]:
                    c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Heart Rate', ?, 'PA90 BLE')", (ts_str, float(bpm)))
                if parsed["hr_list"]:
                    notes.append(f"HR {parsed['hr_list'][-1]} bpm")

                for sp in parsed["spo2_list"][-3:]:
                    c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'PA90 BLE')", (ts_str, float(sp)))
                if parsed["spo2_list"]:
                    notes.append(f"SpO2 {parsed['spo2_list'][-1]}%")

                for sv, dv in parsed["bp_list"][-3:]:
                    c.execute("INSERT INTO blood_pressure (timestamp, systolic, diastolic, context, source) VALUES (?, ?, ?, 'At Rest', 'PA90 BLE')", (ts_str, sv, dv))
                if parsed["bp_list"]:
                    last_bp = parsed["bp_list"][-1]
                    notes.append(f"BP {last_bp[0]}/{last_bp[1]}")

                if parsed["sleep_hrs"] > 0:
                    c.execute(
                        "INSERT INTO sleep_log (date_str, sleep_hrs, bed_time, wake_time, quality, updated_at) VALUES (?, ?, '22:30', '06:30', 'Good', ?) "
                        "ON CONFLICT(date_str) DO UPDATE SET sleep_hrs=excluded.sleep_hrs, updated_at=excluded.updated_at",
                        (d_str, parsed["sleep_hrs"], ts_str)
                    )
                    notes.append(f"Sleep {parsed['sleep_hrs']}h")

            if notes:
                on_log(f"Synced from PA90: {', '.join(notes)}")
            else:
                on_log("PA90 responded—check RX frames above.")
        except Exception as e:
            on_log(f"PA90 BLE error ({type(e).__name__}): {e or repr(e)}")

    threading.Thread(target=_runner, daemon=True).start()
