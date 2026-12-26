import datetime, threading, subprocess, re, time
from shonga_health.database import get_conn

PA90_DEFAULT_MAC = "C0:09:DE:B7:46:67"

def _build_probe_frames() -> list[str]:
    now = datetime.datetime.now()
    y_off = now.year - 2000
    time_payload = bytes([0xAA, 0x0A, 0x01, 0x01, y_off, now.month, now.day, now.hour, now.minute, now.second])
    csum_aa = sum(time_payload) & 0xFF
    frame_aa_time = (time_payload + bytes([csum_aa])).hex()

    frame_ab_bind = "ab000bff918001000000000000"
    frame_ab_time = f"ab000bff938000{now.year:04x}{now.month:02x}{now.day:02x}{now.hour:02x}{now.minute:02x}{now.second:02x}"
    frame_ab_step = "ab0004ff310101"
    frame_ab_hr   = "ab0004ff310901"
    frame_ab_bp   = "ab0004ff311101"
    frame_ab_slp  = "ab0004ff310201"

    frame_bc_sync = "bc0101000101"
    frame_03_step = "03010100"
    frame_03_hr   = "03020100"

    frame_jl_auth = "fedcba00010001ef"
    frame_jl_step = "fedc000101ef"
    frame_jl_hlth = "fedc00020102ef"

    return [
        frame_aa_time, "aa04020101b2", "aa04030101b3", "aa04040101b4",
        frame_ab_bind, frame_ab_time, frame_ab_step, frame_ab_hr, frame_ab_bp, frame_ab_slp,
        frame_bc_sync, frame_03_step, frame_03_hr,
        frame_jl_auth, frame_jl_step, frame_jl_hlth,
    ]

def _decode_pa90_packet(handle_str: str, data: bytes) -> dict:
    res = {"hex": data.hex(" "), "steps": 0, "hr": 0, "sys": 0, "dia": 0, "spo2": 0}
    if len(data) < 3:
        return res

    if data[0] == 0xAA and len(data) >= 7:
        cmd = data[2]
        if cmd in (0x02, 0x12, 0x21) and len(data) >= 8:
            st = int.from_bytes(data[4:7], "big")
            if 0 < st < 150000:
                res["steps"] = st
        elif cmd in (0x03, 0x13, 0x22) and len(data) >= 6:
            if 35 <= data[4] <= 220: res["hr"] = data[4]
            if len(data) >= 7 and 70 <= data[5] <= 100: res["spo2"] = data[5]
        elif cmd in (0x04, 0x14, 0x23) and len(data) >= 7:
            if 60 <= data[4] <= 240 and 40 <= data[5] <= 150:
                res["sys"], res["dia"] = data[4], data[5]

    elif data[0] == 0xAB and len(data) >= 10:
        cmd = data[5]
        if cmd in (0x31, 0x51) and len(data) >= 12:
            st = int.from_bytes(data[6:9], "big")
            if 0 < st < 150000:
                res["steps"] = st
        elif cmd in (0x32, 0x09, 0x11) and len(data) >= 10:
            hr, sp, sys_v, dia_v = data[6], data[7], data[8], data[9]
            if 35 <= hr <= 220: res["hr"] = hr
            if 70 <= sp <= 100: res["spo2"] = sp
            if 60 <= sys_v <= 240 and 40 <= dia_v <= 150:
                res["sys"], res["dia"] = sys_v, dia_v

    elif data[0] == 0xFE and data[1] == 0xDC and len(data) >= 8:
        st = int.from_bytes(data[4:7], "big")
        if 0 < st < 150000:
            res["steps"] = st
        if len(data) >= 9 and 35 <= data[7] <= 220:
            res["hr"] = data[7]

    return res

def _run_gatttool_sync(mac: str, on_log) -> list[dict]:
    captured = []
    cccd_handles = ["0x0009", "0x0033", "0x0085"]
    tx_handles = ["0x0006", "0x0032", "0x0082"]
    on_log(f"Connecting to PA90 [{mac}] on CCCDs {cccd_handles} & TX {tx_handles}...")

    gt = subprocess.Popen(
        ["gatttool", "-t", "public", "-b", mac, "-I"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    try:
        gt.stdin.write("connect\n")
        gt.stdin.flush()
        time.sleep(2.2)

        for ch in cccd_handles:
            gt.stdin.write(f"char-write-req {ch} 0100\n")
            gt.stdin.flush()
            time.sleep(0.3)

        frames = _build_probe_frames()
        for tx_h in tx_handles:
            for hx in frames:
                gt.stdin.write(f"char-write-cmd {tx_h} {hx}\n")
                gt.stdin.flush()
                time.sleep(0.25)

        time.sleep(2.5)
        gt.stdin.write("disconnect\nquit\n")
        gt.stdin.flush()
        out_txt, _ = gt.communicate(timeout=6)
    except Exception:
        gt.kill()
        out_txt = ""

    for line in out_txt.splitlines():
        if "Notification handle" in line or "Indication handle" in line:
            hm = re.search(r"handle\s*=\s*(0x[0-9a-fA-F]+)", line)
            vm = re.search(r"value:\s*([0-9a-fA-F\s]+)", line)
            if vm:
                h_tag = hm.group(1) if hm else "LE"
                raw_b = bytes.fromhex(vm.group(1).strip())
                dec = _decode_pa90_packet(h_tag, raw_b)
                captured.append(dec)
                on_log(f"RX [{h_tag}]: {dec['hex']}")
    return captured

def _save_captured_metrics(captured: list[dict], on_log):
    now_dt = datetime.datetime.now()
    d_str = now_dt.strftime("%Y-%m-%d")
    ts_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    saved_notes = []

    with get_conn() as c:
        for pkt in captured:
            if pkt["steps"] > 0:
                st = pkt["steps"]
                dk, kc = round(st * 0.00076, 2), round(st * 0.045, 1)
                c.execute(
                    "INSERT INTO daily_activity (date_str, steps, kcal_burned, dist_km, updated_at) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(date_str) DO UPDATE SET steps=MAX(daily_activity.steps, excluded.steps), "
                    "kcal_burned=MAX(daily_activity.kcal_burned, excluded.kcal_burned), "
                    "dist_km=MAX(daily_activity.dist_km, excluded.dist_km), updated_at=excluded.updated_at",
                    (d_str, st, kc, dk, ts_str)
                )
                saved_notes.append(f"{st} steps")
            if pkt["hr"] > 0:
                c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'Heart Rate', ?, 'PA90 BLE')", (ts_str, float(pkt["hr"])))
                saved_notes.append(f"{pkt['hr']} bpm")
            if pkt["spo2"] > 0:
                c.execute("INSERT INTO vitals_log (timestamp, metric_type, value, source) VALUES (?, 'SpO2', ?, 'PA90 BLE')", (ts_str, float(pkt["spo2"])))
                saved_notes.append(f"SpO2 {pkt['spo2']}%")
            if pkt["sys"] > 0 and pkt["dia"] > 0:
                c.execute("INSERT INTO blood_pressure (timestamp, systolic, diastolic, context, source) VALUES (?, ?, ?, 'At Rest', 'PA90 BLE')", (ts_str, pkt["sys"], pkt["dia"]))
                saved_notes.append(f"BP {pkt['sys']}/{pkt['dia']}")

    if saved_notes:
        on_log(f"Synced from PA90: {', '.join(dict.fromkeys(saved_notes))}")
    elif captured:
        on_log(f"Received {len(captured)} raw packet(s) from PA90—paste the RX [0x...] lines above so we can map exact byte offsets for your firmware!")
    else:
        on_log("No notification packets captured yet—try starting a Heart Rate measurement on the watch while clicking Sync.")

def sync_pa90_async(on_log):
    def _runner():
        try:
            captured = _run_gatttool_sync(PA90_DEFAULT_MAC, on_log)
            _save_captured_metrics(captured, on_log)
        except Exception as e:
            on_log(f"PA90 BLE error ({type(e).__name__}): {e or repr(e)}")
    threading.Thread(target=_runner, daemon=True).start()
