import datetime, threading, subprocess, re, time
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

def _pack_sma_frame(cmd: int, key: int, payload: bytes = b"", seq: int = 1) -> str:
    """Build a valid Smart-Time Pro (0x05D6 / SMA) 0xAB BLE frame with 8-byte header & CRC16."""
    body = bytes([cmd, key]) + payload
    crc = _crc16_sma(body)
    hdr = bytes([
        0xAB, 0x00,
        (len(body) >> 8) & 0xFF, len(body) & 0xFF,
        (crc >> 8) & 0xFF, crc & 0xFF,
        (seq >> 8) & 0xFF, seq & 0xFF,
    ])
    return (hdr + body).hex()

def _build_probe_frames() -> list[str]:
    now = datetime.datetime.now()
    y_off = max(0, now.year - 2000)
    time_body = bytes([y_off, now.month, now.day, now.hour, now.minute, now.second])
    user_body = bytes([1, 35, 175, 85])  # gender, age, height_cm, weight_kg

    return [
        # SMA / Smart-Time Pro CRC16 frames:
        _pack_sma_frame(0x01, 0x01, b"", 1),          # Bind / Login handshake
        _pack_sma_frame(0x02, 0x01, time_body, 2),   # Set System Time
        _pack_sma_frame(0x02, 0x02, user_body, 3),   # Set User Profile
        _pack_sma_frame(0x02, 0x05, b"", 4),         # Request Battery / Firmware Info
        _pack_sma_frame(0x05, 0x01, b"", 5),         # Request Activity / Steps Data
        _pack_sma_frame(0x05, 0x02, b"", 6),         # Request Heart Rate Data
        _pack_sma_frame(0x05, 0x03, b"", 7),         # Request Sleep Data
        _pack_sma_frame(0x05, 0x04, b"", 8),         # Request Blood Pressure Data
        _pack_sma_frame(0x05, 0x05, b"", 9),         # Request SpO2 Data
        _pack_sma_frame(0x05, 0x20, b"", 10),        # Request Today's Summary
        # Jieli / Sinilink RCSP frames (for AE01 handle 0x0082):
        "fedcba00010001ef",
        "fedc000101ef",
    ]

def _decode_pa90_packet(handle_str: str, data: bytes) -> dict:
    res = {"hex": data.hex(" "), "steps": 0, "hr": 0, "sys": 0, "dia": 0, "spo2": 0}
    if len(data) < 3:
        return res

    # Smart-Time Pro 0xAB response packet (8-byte header + [cmd, key, payload...])
    if data[0] == 0xAB and len(data) >= 12:
        cmd, key = data[8], data[9]
        body = data[10:]
        if cmd == 0x05 and key in (0x01, 0x20) and len(body) >= 4:
            # Try 3-byte or 4-byte step integer in summary payload
            for off in range(0, min(6, len(body) - 2)):
                st = int.from_bytes(body[off:off+3], "big")
                if 10 <= st <= 150000:
                    res["steps"] = st
                    break
        elif cmd == 0x05 and key == 0x02 and len(body) >= 1:
            for b in body:
                if 35 <= b <= 220:
                    res["hr"] = b
                    break
        elif cmd == 0x05 and key == 0x04 and len(body) >= 2:
            for i in range(len(body) - 1):
                if 60 <= body[i] <= 240 and 40 <= body[i+1] <= 150:
                    res["sys"], res["dia"] = body[i], body[i+1]
                    break
        elif cmd == 0x05 and key == 0x05 and len(body) >= 1:
            for b in body:
                if 70 <= b <= 100:
                    res["spo2"] = b
                    break

    return res

def _run_gatttool_sync(mac: str, on_log) -> list[dict]:
    captured = []
    cccd_handles = ["0x0009", "0x0033", "0x0085"]
    tx_handles = ["0x0006", "0x0032", "0x0082"]
    on_log(f"Connecting to PA90 [{mac}] with Smart-Time Pro CRC16 handshake...")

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

        # Read control handle 0x0032 directly to inspect status register
        gt.stdin.write("char-read-hnd 0x0032\n")
        gt.stdin.flush()
        time.sleep(0.3)

        frames = _build_probe_frames()
        for tx_h in tx_handles:
            for hx in frames:
                gt.stdin.write(f"char-write-cmd {tx_h} {hx}\n")
                gt.stdin.flush()
                time.sleep(0.22)

        time.sleep(2.5)
        gt.stdin.write("disconnect\nquit\n")
        gt.stdin.flush()
        out_txt, _ = gt.communicate(timeout=6)
    except Exception:
        gt.kill()
        out_txt = ""

    for line in out_txt.splitlines():
        if "Characteristic value/descriptor:" in line:
            vm = re.search(r"descriptor:\s*([0-9a-fA-F\s]+)", line)
            if vm:
                on_log(f"READ [0x0032]: {vm.group(1).strip()}")
        elif "Notification handle" in line or "Indication handle" in line:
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
        on_log(f"Received {len(captured)} raw packet(s) from PA90—paste the RX [0x...] lines above so we can map exact byte offsets!")
    else:
        on_log("No notification packets captured yet—check READ [0x0032] output above.")

def sync_pa90_async(on_log):
    def _runner():
        try:
            captured = _run_gatttool_sync(PA90_DEFAULT_MAC, on_log)
            _save_captured_metrics(captured, on_log)
        except Exception as e:
            on_log(f"PA90 BLE error ({type(e).__name__}): {e or repr(e)}")
    threading.Thread(target=_runner, daemon=True).start()
