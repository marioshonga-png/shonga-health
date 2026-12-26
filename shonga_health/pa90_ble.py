import asyncio, datetime, threading
from shonga_health.database import get_conn

NUS_RX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX_UUID = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
CTRL_UUID   = "00004a02-0000-1000-8000-00805f9b34fb"
JL_TX_UUID  = "0000ae01-0000-1000-8000-00805f9b34fb"
JL_RX_UUID  = "0000ae02-0000-1000-8000-00805f9b34fb"

# Standard Smart-Time / Jieli / Nordic UART query frames (steps, HR, BP, battery/sync)
PROBE_FRAMES = [
    (NUS_TX_UUID, bytes.fromhex("ab0004ff310101")),   # Smart-Time step & calorie query
    (NUS_TX_UUID, bytes.fromhex("ab0004ff310901")),   # Heart rate / SpO2 / BP telemetry
    (NUS_TX_UUID, bytes.fromhex("cd00051201180001")), # Real-time sensor stream request
    (JL_TX_UUID,  bytes.fromhex("fedc000101ef")),     # Jieli AE01 status/step poll
    (CTRL_UUID,   bytes.fromhex("0100")),             # 4A02 telemetry trigger
]

def _decode_pa90_packet(uuid: str, data: bytearray) -> dict:
    """Decode known Smart-Time / Jieli frames and return raw hex + any extracted metrics."""
    b = bytes(data)
    res = {"hex": b.hex(" "), "steps": 0, "hr": 0, "sys": 0, "dia": 0, "spo2": 0}
    if len(b) < 4:
        return res

    # Smart-Time / FitCloud response header (0xAB ... 0x31)
    if b[0] == 0xAB and len(b) >= 10:
        cmd = b[5] if len(b) > 5 else 0
        # Step / distance / calorie summary frame
        if cmd in (0x31, 0x51) and len(b) >= 12:
            st = int.from_bytes(b[6:9], "big")
            if 0 < st < 150000:
                res["steps"] = st
        # Vitals frame (HR, SpO2, Systolic, Diastolic)
        elif cmd in (0x32, 0x09) and len(b) >= 10:
            hr, sp, sys_v, dia_v = b[6], b[7], b[8], b[9]
            if 35 <= hr <= 220: res["hr"] = hr
            if 70 <= sp <= 100: res["spo2"] = sp
            if 60 <= sys_v <= 240 and 40 <= dia_v <= 150:
                res["sys"], res["dia"] = sys_v, dia_v

    # Jieli AE02 telemetry frame (0xFE 0xDC ...)
    elif b[0] == 0xFE and b[1] == 0xDC and len(b) >= 8:
        st = int.from_bytes(b[4:7], "big")
        if 0 < st < 150000:
            res["steps"] = st
        if len(b) >= 9 and 35 <= b[7] <= 220:
            res["hr"] = b[7]

    return res

async def _scan_and_sync_pa90(on_log):
    try:
        from bleak import BleakScanner, BleakClient
    except ImportError:
        on_log("Install python3-bleak first: sudo dnf install -y python3-bleak")
        return

    on_log("Scanning Bluetooth LE for Polaroid Boost (PA90)...")
    devices = await BleakScanner.discover(timeout=8.0)
    target = None
    for d in devices:
        name = (d.name or "").strip()
        if "PA90" in name.upper() or "POLAROID" in name.upper():
            target = d
            break

    if not target:
        found_names = [f"{d.name or 'Unknown'} ({d.address})" for d in devices[:8]]
        on_log(f"PA90 not found in scan. Ensure Gadgetbridge/Smart-Time Pro is disconnected. Seen: {', '.join(found_names) or 'none'}")
        return

    on_log(f"Found {target.name} [{target.address}] (Polaroid Boost BLE). Connecting...")
    captured = []

    import subprocess
    subprocess.run(["bluetoothctl", "disconnect", target.address], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(0.5)
    async with BleakClient(target, timeout=25.0) as client:
        on_log(f"Connected to {target.name}. Subscribing to GATT notify channels...")

        def _on_notify(sender, data: bytearray):
            uuid_str = getattr(sender, "uuid", str(sender))
            decoded = _decode_pa90_packet(uuid_str, data)
            captured.append(decoded)
            on_log(f"RX [{uuid_str[:8]}]: {decoded['hex']}")

        for notify_uuid in (NUS_RX_UUID, CTRL_UUID, JL_RX_UUID):
            try:
                await client.start_notify(notify_uuid, _on_notify)
            except Exception:
                pass

        for tx_uuid, frame in PROBE_FRAMES:
            try:
                await client.write_gatt_char(tx_uuid, frame, response=False)
                await asyncio.sleep(0.6)
            except Exception:
                pass

        await asyncio.sleep(2.5)

    # Save any decoded metrics into SQLite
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
        on_log(f"Received {len(captured)} raw hex packet(s) from PA90—paste the RX hex lines above so we can map exact byte offsets for your firmware!")
    else:
        on_log("Connected to PA90, but no notification frames returned yet—start HR/BP measurement on the watch while scanning to capture live notify frames.")

def sync_pa90_async(on_log):
    def _runner():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_scan_and_sync_pa90(on_log))
        except Exception as e:
            on_log(f"PA90 BLE error ({type(e).__name__}): {e or repr(e)}")
        finally:
            loop.close()
    threading.Thread(target=_runner, daemon=True).start()
