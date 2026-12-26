import datetime, threading, subprocess, re, time
from shonga_health.database import get_conn

PA90_DEFAULT_MAC = "C0:09:DE:B7:46:67"

PROBE_HEX = [
    "ab0004ff310101",
    "ab0004ff310901",
    "cd00051201180001",
    "fedc000101ef",
]

def _decode_pa90_packet(src_tag: str, data: bytes) -> dict:
    res = {"hex": data.hex(" "), "steps": 0, "hr": 0, "sys": 0, "dia": 0, "spo2": 0}
    if len(data) < 4:
        return res

    if data[0] == 0xAB and len(data) >= 10:
        cmd = data[5] if len(data) > 5 else 0
        if cmd in (0x31, 0x51) and len(data) >= 12:
            st = int.from_bytes(data[6:9], "big")
            if 0 < st < 150000:
                res["steps"] = st
        elif cmd in (0x32, 0x09) and len(data) >= 10:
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
    on_log(f"Discovering GATT handles on {mac} (LE Public)...")
    proc_chars = subprocess.run(
        ["gatttool", "-t", "public", "-b", mac, "--characteristics"],
        capture_output=True, text=True, timeout=15
    )
    if proc_chars.returncode != 0 or not proc_chars.stdout.strip():
        err_msg = (proc_chars.stderr or proc_chars.stdout or "No response").strip()
        on_log(f"LE Public characteristic scan note: {err_msg}")
        return captured

    tx_handles = []
    rx_cccd_handles = []
    for line in proc_chars.stdout.splitlines():
        m = re.search(r"char value handle = (0x[0-9a-fA-F]+), uuid = ([0-9a-fA-F-]+)", line)
        if not m:
            continue
        val_h, uuid_s = m.group(1), m.group(2).lower()
        val_int = int(val_h, 16)
        if any(u in uuid_s for u in ("6e400002", "0000ae01", "00004a02")):
            tx_handles.append((val_h, uuid_s[:8]))
        if any(u in uuid_s for u in ("6e400003", "0000ae02", "00004a02")):
            rx_cccd_handles.append((f"0x{val_int + 1:04x}", uuid_s[:8]))

    on_log(f"Mapped TX handles {[h[0] for h in tx_handles]} & Notify CCCDs {[h[0] for h in rx_cccd_handles]}. Listening...")

    gt = subprocess.Popen(
        ["gatttool", "-t", "public", "-b", mac, "-I"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    try:
        gt.stdin.write("connect\n")
        gt.stdin.flush()
        time.sleep(2.5)

        for cccd_h, _ in rx_cccd_handles:
            gt.stdin.write(f"char-write-req {cccd_h} 0100\n")
            gt.stdin.flush()
            time.sleep(0.35)

        for tx_h, _ in tx_handles:
            for hx in PROBE_HEX:
                gt.stdin.write(f"char-write-cmd {tx_h} {hx}\n")
                gt.stdin.flush()
                time.sleep(0.45)

        time.sleep(2.5)
        gt.stdin.write("disconnect\nquit\n")
        gt.stdin.flush()
        out_txt, _ = gt.communicate(timeout=6)
    except Exception:
        gt.kill()
        out_txt = ""

    for line in out_txt.splitlines():
        if "Notification handle" in line or "Indication handle" in line:
            vm = re.search(r"value:\s*([0-9a-fA-F\s]+)", line)
            if vm:
                raw_b = bytes.fromhex(vm.group(1).strip())
                dec = _decode_pa90_packet("gatttool", raw_b)
                captured.append(dec)
                on_log(f"RX [LE]: {dec['hex']}")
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
        on_log(f"Received {len(captured)} raw hex packet(s) from PA90—paste the RX lines above so we can map exact byte offsets for your firmware!")
    else:
        on_log("No notification packets captured yet—ensure watch screen is awake and phone Bluetooth is off.")

def sync_pa90_async(on_log):
    def _runner():
        try:
            captured = _run_gatttool_sync(PA90_DEFAULT_MAC, on_log)
            _save_captured_metrics(captured, on_log)
        except Exception as e:
            on_log(f"PA90 BLE error ({type(e).__name__}): {e or repr(e)}")
    threading.Thread(target=_runner, daemon=True).start()
