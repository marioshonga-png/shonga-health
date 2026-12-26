import json, datetime, threading, urllib.request, urllib.parse
from shonga_health.database import get_conn

# Comprehensive Offline Food Catalog: (kcal, protein_g, carbs_g, fat_g) per 100g
LOCAL_FOODS = {
    # South African Staples & Traditional Dishes
    "Pap / Maize Meal (Stiff, Cooked)": (80.0, 1.8, 17.5, 0.3),
    "Soft Porridge / Slap Pap (Cooked)": (54.0, 1.2, 11.8, 0.2),
    "Samp & Beans (Umngqusho, Cooked)": (132.0, 5.4, 24.5, 1.1),
    "Beef Biltong (Lean, Dried)": (250.0, 53.0, 1.5, 3.5),
    "Droewors (Dried Sausage)": (420.0, 38.0, 2.0, 29.0),
    "Boerewors (Grilled)": (315.0, 16.0, 1.5, 27.0),
    "Chakalaka (Mild / Spicy Relish)": (78.0, 2.1, 10.5, 3.0),
    "Bobotie (Cape Malay Beef)": (185.0, 13.5, 11.0, 9.8),
    "Vetkoek (Plain Fried Dough)": (310.0, 7.2, 46.0, 10.8),
    "Chicken Bunny Chow (Quarter)": (215.0, 11.5, 25.0, 7.6),
    "Amasi / Maas (Full Cream Fermented Milk)": (64.0, 3.3, 4.6, 3.6),
    "Buttermilk Rusk (Ouma Style)": (435.0, 8.2, 66.0, 15.0),
    "Koeksister (Syrup Twisted Doughnut)": (395.0, 4.5, 62.0, 14.5),
    "Malva Pudding": (340.0, 4.2, 54.0, 12.0),
    "Rooibos Tea (Unsweetened)": (1.0, 0.0, 0.2, 0.0),

    # Poultry, Meat & Eggs
    "Chicken Breast (Grilled, Skinless)": (165.0, 31.0, 0.0, 3.6),
    "Chicken Thigh (Roasted, Skinless)": (209.0, 26.0, 0.0, 10.9),
    "Chicken Drumstick (Grilled)": (195.0, 24.0, 0.0, 10.2),
    "Beef Steak (Sirloin, Lean Grilled)": (212.0, 29.0, 0.0, 9.8),
    "Beef Mince (Lean, Cooked)": (215.0, 26.0, 0.0, 11.5),
    "Lamb Chop (Grilled, Trimmed)": (258.0, 25.5, 0.0, 16.5),
    "Pork Loin Chop (Grilled, Lean)": (196.0, 27.3, 0.0, 8.9),
    "Turkey Breast (Roasted)": (147.0, 30.1, 0.0, 2.1),
    "Boiled Egg (Whole)": (155.0, 13.0, 1.1, 11.0),
    "Scrambled Eggs (2 Eggs, Light Butter)": (166.0, 11.0, 1.6, 12.2),
    "Egg Whites (Cooked)": (52.0, 10.9, 0.7, 0.2),

    # Fish & Seafood
    "Salmon (Baked / Grilled)": (208.0, 20.0, 0.0, 13.0),
    "Hake Fillet (Baked / Grilled)": (92.0, 19.5, 0.0, 1.3),
    "Tuna (Canned in Water, Drained)": (116.0, 25.5, 0.0, 0.8),
    "Sardines / Pilchards (in Tomato Sauce)": (158.0, 17.5, 3.2, 8.4),
    "Prawns / Shrimp (Steamed)": (99.0, 24.0, 0.2, 0.3),
    "Mackerel (Grilled)": (262.0, 23.8, 0.0, 17.8),

    # Grains, Breads & Starches
    "Oats / Jungle Oats (Cooked in Water)": (71.0, 2.5, 12.0, 1.5),
    "Oats (Dry Rolled)": (379.0, 13.2, 67.7, 6.5),
    "Brown Rice (Cooked)": (112.0, 2.6, 23.5, 0.9),
    "White Rice (Cooked)": (130.0, 2.7, 28.0, 0.3),
    "Basmati Rice (Cooked)": (121.0, 3.5, 25.2, 0.4),
    "Quinoa (Cooked)": (120.0, 4.4, 21.3, 1.9),
    "Whole Wheat Bread": (247.0, 13.0, 41.0, 3.4),
    "White Bread": (265.0, 9.0, 49.0, 3.2),
    "Sourdough Bread": (272.0, 10.8, 51.9, 1.8),
    "Whole Wheat Pasta (Cooked)": (124.0, 5.3, 26.5, 0.5),
    "White Pasta / Spaghetti (Cooked)": (158.0, 5.8, 30.9, 0.9),
    "Sweet Potato (Baked)": (90.0, 2.0, 20.7, 0.1),
    "Potato (Boiled, Skin On)": (87.0, 1.9, 20.1, 0.1),
    "Butternut Squash (Roasted)": (45.0, 1.0, 11.7, 0.1),

    # Legumes, Beans & Plant Proteins
    "Lentils (Brown / Green, Cooked)": (116.0, 9.0, 20.1, 0.4),
    "Chickpeas (Cooked / Canned)": (164.0, 8.9, 27.4, 2.6),
    "Black Beans (Cooked)": (132.0, 8.9, 23.7, 0.5),
    "Red Kidney Beans (Cooked)": (127.0, 8.7, 22.8, 0.5),
    "Baked Beans (in Tomato Sauce)": (94.0, 4.7, 17.5, 0.5),
    "Tofu (Firm)": (144.0, 17.3, 2.8, 8.7),
    "Hummus": (166.0, 7.9, 14.3, 9.6),

    # Vegetables
    "Broccoli (Steamed)": (35.0, 2.4, 7.2, 0.4),
    "Spinach / Morogo (Cooked)": (23.0, 3.0, 3.8, 0.3),
    "Kale (Steamed)": (35.0, 2.9, 4.4, 1.5),
    "Carrots (Raw / Steamed)": (41.0, 0.9, 9.6, 0.2),
    "Tomatoes (Fresh)": (18.0, 0.9, 3.9, 0.2),
    "Cucumber (Fresh)": (15.0, 0.7, 3.6, 0.1),
    "Bell Peppers / Sweet Peppers": (31.0, 1.0, 6.0, 0.3),
    "Green Beans (Steamed)": (35.0, 1.9, 7.9, 0.1),
    "Cauliflower (Steamed)": (23.0, 1.8, 4.1, 0.5),
    "Cabbage (Shredded / Steamed)": (25.0, 1.3, 5.8, 0.1),
    "Mushrooms (Sauteed / Grilled)": (28.0, 3.1, 4.3, 0.5),
    "Onion (Raw / Cooked)": (40.0, 1.1, 9.3, 0.1),
    "Mixed Green Salad (No Dressing)": (17.0, 1.2, 3.2, 0.2),

    # Fruits
    "Avocado": (160.0, 2.0, 8.5, 14.7),
    "Banana": (89.0, 1.1, 22.8, 0.3),
    "Apple": (52.0, 0.3, 13.8, 0.2),
    "Orange": (47.0, 0.9, 11.8, 0.1),
    "Naartjie / Mandarin": (53.0, 0.8, 13.3, 0.3),
    "Strawberries": (32.0, 0.7, 7.7, 0.3),
    "Blueberries": (57.0, 0.7, 14.5, 0.3),
    "Grapes": (69.0, 0.7, 18.1, 0.2),
    "Watermelon": (30.0, 0.6, 7.6, 0.2),
    "Pineapple": (50.0, 0.5, 13.1, 0.1),
    "Mango": (60.0, 0.8, 15.0, 0.4),
    "Pear": (57.0, 0.4, 15.2, 0.1),

    # Dairy & Alternatives
    "Greek Yogurt (Plain, Low Fat)": (59.0, 10.0, 3.6, 0.4),
    "Full Cream Milk": (61.0, 3.2, 4.8, 3.3),
    "Low Fat / 2% Milk": (50.0, 3.3, 4.8, 2.0),
    "Skim / Fat-Free Milk": (34.0, 3.4, 5.0, 0.1),
    "Unsweetened Almond Milk": (15.0, 0.6, 0.3, 1.2),
    "Cheddar Cheese": (403.0, 24.9, 1.3, 33.1),
    "Cottage Cheese (Low Fat)": (82.0, 11.1, 3.4, 2.3),
    "Mozzarella Cheese": (280.0, 27.5, 3.1, 17.1),
    "Butter": (717.0, 0.9, 0.1, 81.1),

    # Nuts, Seeds, Oils & Condiments
    "Almonds (Raw / Roasted)": (579.0, 21.2, 21.6, 49.9),
    "Peanuts (Roasted, Unsalted)": (567.0, 25.8, 16.1, 49.2),
    "Peanut Butter (Smooth / Crunchy)": (588.0, 25.1, 20.0, 50.4),
    "Walnuts": (654.0, 15.2, 13.7, 65.2),
    "Chia Seeds": (486.0, 16.5, 42.1, 30.7),
    "Olive Oil (Extra Virgin)": (884.0, 0.0, 0.0, 100.0),
    "Honey": (304.0, 0.3, 82.4, 0.0),
    "Dark Chocolate (70–85% Cocoa)": (598.0, 7.8, 45.9, 42.6),
    "Whey Protein Powder (100g)": (380.0, 78.0, 8.0, 4.5),

    # Beverages
    "Black Coffee (Unsweetened)": (2.0, 0.3, 0.0, 0.0),
    "Cappuccino (Whole Milk, No Sugar)": (46.0, 2.4, 3.8, 2.4),
    "Green Tea (Unsweetened)": (1.0, 0.2, 0.0, 0.0),
    "Orange Juice (100% Pure)": (45.0, 0.7, 10.4, 0.2),
    "Cola / Regular Soda": (42.0, 0.0, 10.6, 0.0),
    "Diet / Zero Sugar Soda": (0.0, 0.0, 0.0, 0.0),
}

DISCLAIMER = (
    "IMPORTANT NOTICE: This local AI wellness feedback is designed purely to encourage "
    "healthy habits and positive behaviors. It is NOT a medical diagnosis and does NOT "
    "replace medical consultation or professional clinical opinion."
)

def _ensure_food_catalog():
    with get_conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS foods_catalog (
                food_name TEXT PRIMARY KEY,
                kcal REAL NOT NULL,
                protein REAL DEFAULT 0.0,
                carbs REAL DEFAULT 0.0,
                fat REAL DEFAULT 0.0,
                source TEXT DEFAULT 'Offline',
                added_at TEXT
            )
        """)
        cnt = c.execute("SELECT COUNT(*) AS n FROM foods_catalog").fetchone()["n"]
        if cnt < len(LOCAL_FOODS):
            now_s = datetime.datetime.now().isoformat(timespec="seconds")
            for fname, (kcal, prot, carb, fat) in LOCAL_FOODS.items():
                c.execute(
                    "INSERT OR IGNORE INTO foods_catalog (food_name, kcal, protein, carbs, fat, source, added_at) VALUES (?, ?, ?, ?, ?, 'Offline', ?)",
                    (fname, kcal, prot, carb, fat, now_s)
                )

def save_foods_to_local_db(items: dict, source: str = "Online"):
    if not items:
        return
    _ensure_food_catalog()
    now_s = datetime.datetime.now().isoformat(timespec="seconds")
    with get_conn() as c:
        for fname, vals in items.items():
            if isinstance(vals, dict):
                kcal = float(vals.get("kcal", 0.0))
                prot = float(vals.get("protein", 0.0))
                carb = float(vals.get("carbs", 0.0))
                fat = float(vals.get("fat", 0.0))
            else:
                kcal, prot, carb, fat = float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3])
            c.execute(
                "INSERT OR REPLACE INTO foods_catalog (food_name, kcal, protein, carbs, fat, source, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (fname, kcal, prot, carb, fat, source, now_s)
            )
            LOCAL_FOODS[fname] = (kcal, prot, carb, fat)

def get_food_nutrients(food_name: str) -> dict | None:
    _ensure_food_catalog()
    with get_conn() as c:
        row = c.execute(
            "SELECT kcal, protein, carbs, fat FROM foods_catalog WHERE food_name=?",
            (food_name,)
        ).fetchone()
    if row:
        return {
            "kcal": float(row["kcal"]),
            "protein": float(row["protein"]),
            "carbs": float(row["carbs"]),
            "fat": float(row["fat"]),
        }
    if food_name in LOCAL_FOODS:
        v = LOCAL_FOODS[food_name]
        if isinstance(v, dict):
            return v
        return {"kcal": float(v[0]), "protein": float(v[1]), "carbs": float(v[2]), "fat": float(v[3])}
    return None

def search_local_foods(query: str = "") -> list[str]:
    _ensure_food_catalog()
    q = (query or "").strip().lower()
    with get_conn() as c:
        if q:
            rows = c.execute(
                "SELECT food_name FROM foods_catalog WHERE LOWER(food_name) LIKE ? ORDER BY food_name ASC",
                (f"%{q}%",)
            ).fetchall()
        else:
            rows = c.execute("SELECT food_name FROM foods_catalog ORDER BY food_name ASC").fetchall()
    return [r["food_name"] for r in rows]

def search_open_food_facts_async(query: str, on_done):
    def _w():
        q = (query or "").strip()
        if not q:
            on_done({}, "Type a food name first.")
            return
        try:
            url = (
                "https://openfoodfacts.org"
                + urllib.parse.quote(q)
                + "&search_simple=1&action=process&json=1&page_size=15"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "ShongaHealthTracker/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            found = {}
            for prod in data.get("products", []):
                name = (prod.get("product_name") or "").strip()
                brand = (prod.get("brands") or "").split(",")[0].strip()
                nutr = prod.get("nutriments", {})
                kcal = nutr.get("energy-kcal_100g")
                if name and kcal is not None:
                    label = f"{name[:38]} ({brand[:16]})" if brand else f"{name[:44]} (Saved)"
                    found[label] = {
                        "kcal": round(float(kcal), 1),
                        "protein": round(float(nutr.get("proteins_100g") or 0.0), 1),
                        "carbs": round(float(nutr.get("carbohydrates_100g") or 0.0), 1),
                        "fat": round(float(nutr.get("fat_100g") or 0.0), 1),
                    }
            if found:
                save_foods_to_local_db(found, source="OpenFoodFacts")
                on_done(found, "")
            else:
                on_done({}, f"No online matches found for '{q}'.")
        except Exception as e:
            on_done({}, f"Online search error: {e}")
    threading.Thread(target=_w, daemon=True).start()

def get_day_energy_summary(date_str: str, calorie_goal: float = 2000.0) -> dict:
    with get_conn() as c:
        m_row = c.execute("SELECT COALESCE(SUM(kcal), 0) AS k FROM meals_log WHERE substr(timestamp,1,10)=?", (date_str,)).fetchone()
        a_row = c.execute("SELECT COALESCE(kcal_burned, 0) AS b FROM daily_activity WHERE date_str=?", (date_str,)).fetchone()
    consumed = round(float(m_row["k"]), 1) if m_row else 0.0
    burned = round(float(a_row["b"]), 1) if a_row else 0.0
    net = round(consumed - burned, 1)
    diff = round(net - calorie_goal, 1)
    if diff <= 0:
        status = f"CALORIE DEFICIT: {abs(diff):.0f} kcal below {calorie_goal:.0f} target"
    else:
        status = f"CALORIE OVERLOAD: {diff:.0f} kcal above {calorie_goal:.0f} target"
    return {"consumed": consumed, "burned": burned, "net": net, "status": status}

def _gather_ai_metrics() -> dict:
    today_s = datetime.date.today().isoformat()
    with get_conn() as c:
        acts = c.execute("SELECT steps, kcal_burned FROM daily_activity ORDER BY date_str DESC LIMIT 7").fetchall()
        slps = c.execute("SELECT sleep_hrs FROM sleep_log ORDER BY date_str DESC LIMIT 7").fetchall()
        bps = c.execute("SELECT systolic, diastolic FROM blood_pressure WHERE context='At Rest' ORDER BY timestamp DESC LIMIT 10").fetchall()
        wts = c.execute("SELECT value FROM vitals_log WHERE metric_type='Weight' ORDER BY timestamp ASC LIMIT 10").fetchall()
        spo2 = c.execute("SELECT value FROM vitals_log WHERE metric_type='SpO2' ORDER BY timestamp DESC LIMIT 1").fetchone()
    energy = get_day_energy_summary(today_s)
    steps_l = [int(r["steps"]) for r in acts]
    slp_l = [float(r["sleep_hrs"]) for r in slps]
    wt_l = [float(r["value"]) for r in wts]
    return {
        "avg_steps_7d": round(sum(steps_l) / len(steps_l)) if steps_l else 0,
        "avg_sleep_hrs_7d": round(sum(slp_l) / len(slp_l), 1) if slp_l else 0.0,
        "avg_rest_bp": f"{round(sum(r['systolic'] for r in bps)/len(bps))}/{round(sum(r['diastolic'] for r in bps)/len(bps))}" if bps else None,
        "latest_weight_kg": wt_l[-1] if wt_l else None,
        "weight_change_kg": round(wt_l[-1] - wt_l[0], 1) if len(wt_l) >= 2 else 0.0,
        "latest_spo2": int(spo2["value"]) if spo2 else None,
        "today_calorie_status": energy["status"],
    }

def _offline_inspirational_coaching(m: dict) -> str:
    well, improve = [], []
    if m["avg_steps_7d"] >= 7000:
        well.append(f"• Daily Steps ({m['avg_steps_7d']:,}/day): Fantastic consistency—your daily movement is building strong cardiovascular momentum!")
    else:
        improve.append(f"• Daily Steps ({m['avg_steps_7d']:,}/day): Adding a brisk 15-minute walk after meals is an easy win toward 7,000+ daily steps.")
    if m["avg_sleep_hrs_7d"] >= 7.0:
        well.append(f"• Sleep Recovery ({m['avg_sleep_hrs_7d']} hrs/night): Great recovery! Solid sleep supports energy and appetite regulation.")
    elif m["avg_sleep_hrs_7d"] > 0:
        improve.append(f"• Sleep Recovery ({m['avg_sleep_hrs_7d']} hrs/night): Aiming for 7–8 hours helps boost fat-loss recovery and daily energy.")
    if m["avg_rest_bp"]:
        sv = int(m["avg_rest_bp"].split("/")[0])
        if sv < 130:
            well.append(f"• Resting Blood Pressure ({m['avg_rest_bp']} mmHg): Steady numbers—keep up the regular walks and hydration!")
        else:
            improve.append(f"• Resting Blood Pressure ({m['avg_rest_bp']} mmHg): Consistent movement, stress management, and mindful sodium intake support healthier resting readings.")
    if m["latest_weight_kg"] is not None:
        if m["weight_change_kg"] < 0:
            well.append(f"• Weight Trend ({m['latest_weight_kg']} kg, {m['weight_change_kg']:+.1f} kg): Downward progress—your discipline is paying off!")
        else:
            improve.append(f"• Weight Trend ({m['latest_weight_kg']} kg, {m['weight_change_kg']:+.1f} kg): Stay patient and consistent with portion logging—sustainable progress compounds daily.")
    if "DEFICIT" in m["today_calorie_status"]:
        well.append(f"• Calorie Balance ({m['today_calorie_status']}): Great mindful tracking today!")
    else:
        improve.append(f"• Calorie Balance ({m['today_calorie_status']}): Pair balanced portions with light activity to stay within your target.")
    if not well:
        well.append("• Tracking Consistency: Logging your health metrics daily is the strongest predictor of lasting positive change!")
    if not improve:
        improve.append("• Maintain Momentum: All tracked metrics are looking strong—keep up your daily routine!")
    return (
        "YOU ARE DOING WELL IN THE FOLLOWING METRICS:\n" + "\n".join(well)
        + "\n\nMETRICS THAT REQUIRE IMPROVEMENT:\n" + "\n".join(improve)
        + "\n\nOVERALL HEALTH DIRECTION: Every metric you log builds awareness and momentum toward your goals. Keep going!\n\n"
        + DISCLAIMER
    )

def submit_to_local_ai_async(on_done):
    def _w():
        m = _gather_ai_metrics()
        prompt = (
            "You are an inspirational, warm health and weight-loss encouragement coach running locally. "
            "Respond in an uplifting tone using these exact headings:\n"
            "YOU ARE DOING WELL IN THE FOLLOWING METRICS:\n(bullet list)\n\n"
            "METRICS THAT REQUIRE IMPROVEMENT:\n(bullet list)\n\n"
            "OVERALL HEALTH DIRECTION:\n(1-2 inspiring sentences encouraging good behaviors).\n"
            f"Metrics: {json.dumps(m)}"
        )
        for model in ("gemma3:1b", "llama3.2", "llama3.1", "gemma2", "mistral", "phi3"):
            try:
                payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
                req = urllib.request.Request("http://127.0.0", data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    txt = (json.loads(resp.read().decode("utf-8")).get("response") or "").strip()
                if txt:
                    on_done(f"{txt}\n\n{DISCLAIMER}")
                    return
            except Exception:
                continue
        on_done(_offline_inspirational_coaching(m))
    threading.Thread(target=_w, daemon=True).start()
