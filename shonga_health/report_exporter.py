import os, io, datetime, pathlib
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from shonga_health.ai_narrator import compute_period_analytics, generate_ai_narratives

RANGE_DAYS = {
    "1 Week": 7, "2 Weeks": 14, "1 Month": 30, "2 Months": 60,
    "3 Months": 90, "6 Months": 180, "1 Year": 365, "2 Years": 730, "All Time": 36500
}

def _shade_cell(cell, hex_color: str):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)

def _set_cell_margins(cell, top=90, bottom=90, left=130, right=130):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)

def _set_cell_borders(cell, color="2E3748", sz="6"):
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)

def _clear_table_borders(tbl):
    tblPr = tbl._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '</w:tblBorders>'
    )
    tblPr.append(borders)

def _draw_rounded_widget(ax, x, y, w, h, facecolor="#182030", edgecolor="#00e5ff", lw=1.6, alpha=0.88):
    box = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.004,rounding_size=0.018",
        facecolor=facecolor, edgecolor=edgecolor, linewidth=lw, alpha=alpha,
        transform=ax.transAxes, zorder=2
    )
    ax.add_patch(box)

def _render_graphical_dashboard_page(doc, stats: dict, range_label: str):
    fig = plt.figure(figsize=(8.2, 10.6), dpi=220)
    fig.patch.set_facecolor("#0b0f19")
    bg_ax = fig.add_axes([0, 0, 1, 1])
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")

    # Optional app collage background with dark overlay
    collage_path = pathlib.Path(__file__).resolve().parent / "assets" / "dashboard_collage.png"
    if collage_path.exists():
        try:
            img = plt.imread(str(collage_path))
            bg_ax.imshow(img, extent=[0, 1, 0, 1], aspect="auto", alpha=0.22, zorder=0)
        except Exception:
            pass
    bg_ax.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="square,pad=0", facecolor="#0b0f19", alpha=0.72, zorder=1))

    # Top Header & Welcome Banner Widget
    _draw_rounded_widget(bg_ax, 0.03, 0.885, 0.94, 0.088, facecolor="#141e33", edgecolor="#00e5ff", lw=1.8, alpha=0.92)
    bg_ax.text(0.05, 0.942, f"SHONGA HEALTH SUITE  •  {stats['full_name'].upper()}", color="#00e5ff", fontsize=14, fontweight="bold", zorder=3)
    bg_ax.text(
        0.05, 0.905,
        f"Age: {stats['age']} (DOB: {stats['dob']})  |  Height: {stats['height_cm']:.0f} cm  |  Clocked Period: {range_label} ({stats['cutoff']} to {datetime.date.today().isoformat()})",
        color="#e2e8f0", fontsize=8.8, zorder=3
    )

    # Energy & Inception Clock Strip Widget
    _draw_rounded_widget(bg_ax, 0.03, 0.818, 0.94, 0.052, facecolor="#161c28", edgecolor="#334155", lw=1.2, alpha=0.90)
    bg_ax.text(
        0.50, 0.844,
        f"Inception Steps: {stats['inception_steps']:,} (since {stats['inception_date']})    |    "
        f"Food Intake: {stats['food_kcal']:.0f} kcal    |    Active Burn: {stats['period_burned_kcal']:.0f} kcal    |    "
        f"Weight Shift: {stats['wt_delta']:+.2f} kg ({stats['mo_wt_rate']:+.2f} kg/mo)",
        color="#ffd54f", fontsize=8.5, fontweight="bold", ha="center", va="center", zorder=3
    )

    # 5 Graphical KPI Cards Row
    cards = [
        ("DAILY STEPS", "#00e5ff", f"{stats['daily_steps_avg']:,}/d", f"Total: {stats['period_steps']:,}", f"Dist: {stats['period_dist_km']:.1f} km", min(1.0, stats['daily_steps_avg'] / 10000.0)),
        ("SLEEP RECOVERY", "#b388ff", f"{stats['avg_sleep_d']:.1f} hrs", f"{round(stats['avg_sleep_d']*7, 1)} hrs/wk", f"{len(stats['raw_slp'])} nights logged", min(1.0, stats['avg_sleep_d'] / 8.0)),
        ("EXERCISE BURN", "#ff9100", f"{stats['exercise_kcal']:.0f} kcal", f"{stats['exercise_hours']:.1f} hrs total", f"{stats['weekly_ex_min']} min/wk", min(1.0, stats['weekly_ex_min'] / 150.0)),
        ("AVG REST BP", "#ff5252", f"{stats['avg_rest_sys']}/{stats['avg_rest_dia']}" if stats["avg_rest_sys"] else "--/--", "mmHg (At Rest)", f"{len(stats['raw_bp'])} readings", 0.85 if stats["avg_rest_sys"] else 0.0),
        ("HR • SpO2 • WT", "#1de9b6", f"{stats['avg_hr'] or '--'} bpm", f"SpO2: {stats['avg_spo2'] or '--'}%", f"Wt: {stats['wt_end'] or '--'} kg (BMI {stats['bmi'] or '--'})", 0.90 if stats["avg_hr"] else 0.0),
    ]
    card_w = 0.176
    gap = 0.015
    for idx, (c_title, c_col, c_big, c_sub1, c_sub2, pct) in enumerate(cards):
        cx = 0.03 + idx * (card_w + gap)
        cy = 0.625
        ch = 0.175
        _draw_rounded_widget(bg_ax, cx, cy, card_w, ch, facecolor="#151b26", edgecolor=c_col, lw=1.6, alpha=0.92)
        bg_ax.text(cx + card_w / 2, cy + ch - 0.025, c_title, color=c_col, fontsize=8.0, fontweight="bold", ha="center", zorder=3)
        bg_ax.text(cx + card_w / 2, cy + ch - 0.068, c_big, color="#ffffff", fontsize=12.5, fontweight="bold", ha="center", zorder=3)
        bg_ax.text(cx + card_w / 2, cy + ch - 0.102, c_sub1, color="#cbd5e1", fontsize=7.8, ha="center", zorder=3)
        bg_ax.text(cx + card_w / 2, cy + ch - 0.128, c_sub2, color="#94a3b8", fontsize=7.4, ha="center", zorder=3)
        # Mini graphical progress bar inside card
        bar_x, bar_y, bar_w, bar_h = cx + 0.014, cy + 0.018, card_w - 0.028, 0.010
        bg_ax.add_patch(FancyBboxPatch((bar_x, bar_y), bar_w, bar_h, boxstyle="round,pad=0,rounding_size=0.004", facecolor="#263042", edgecolor="none", zorder=3))
        if pct > 0:
            bg_ax.add_patch(FancyBboxPatch((bar_x, bar_y), bar_w * pct, bar_h, boxstyle="round,pad=0,rounding_size=0.004", facecolor=c_col, edgecolor="none", zorder=4))
    # Middle Row: Left = Workouts & Nutrition Graphical Summary Widget | Right = Blood Pressure Trend Widget
    _draw_rounded_widget(bg_ax, 0.03, 0.345, 0.455, 0.26, facecolor="#151b26", edgecolor="#ff9100", lw=1.4, alpha=0.90)
    bg_ax.text(0.05, 0.580, "WORKOUTS & NUTRITION SNAPSHOT", color="#ff9100", fontsize=9.5, fontweight="bold", zorder=3)
    wrk_recent = stats["raw_wrk"][-4:]
    wy = 0.548
    if wrk_recent:
        for w in wrk_recent:
            bg_ax.text(0.05, wy, f"• {w['date_str'][5:]}  {w['exercise_type']} ({w['duration_min']:.0f}m, {w['calories']:.0f} kcal)", color="#ffe0b2", fontsize=7.8, zorder=3)
            wy -= 0.024
    else:
        bg_ax.text(0.05, wy, "• No structured workouts logged in this window.", color="#94a3b8", fontsize=7.8, zorder=3)

    bg_ax.text(0.05, 0.440, "RECENT MEAL LOGS", color="#ffd54f", fontsize=9.0, fontweight="bold", zorder=3)
    my = 0.412
    meals_recent = stats["raw_meals"][-3:]
    if meals_recent:
        for m in meals_recent:
            bg_ax.text(0.05, my, f"• {m['food_name'][:26]} ({m['grams']:.0f}g) — {m['kcal']:.0f} kcal", color="#fff8e1", fontsize=7.8, zorder=3)
            my -= 0.023
    else:
        bg_ax.text(0.05, my, "• No meals logged in this window.", color="#94a3b8", fontsize=7.8, zorder=3)

    # Right Middle Card: Embedded Blood Pressure Line Chart
    _draw_rounded_widget(bg_ax, 0.515, 0.345, 0.455, 0.26, facecolor="#151b26", edgecolor="#ff5252", lw=1.4, alpha=0.90)
    bg_ax.text(0.535, 0.580, "BLOOD PRESSURE TREND (mmHg)", color="#ff5252", fontsize=9.5, fontweight="bold", zorder=3)
    bp_ax = fig.add_axes([0.555, 0.375, 0.395, 0.185], zorder=4)
    bp_ax.set_facecolor("#0f172a")
    bp_ax.tick_params(colors="#cbd5e1", labelsize=7)
    for sp in bp_ax.spines.values():
        sp.set_color("#334155")
    bp_ax.grid(True, color="#334155", linestyle="--", linewidth=0.5, alpha=0.5)
    bp_hist = stats["raw_bp"][-12:]
    if bp_hist:
        bx = range(len(bp_hist))
        bp_ax.plot(bx, [r["systolic"] for r in bp_hist], marker="o", markersize=3.5, color="#ff5252", lw=1.8, label="Sys")
        bp_ax.plot(bx, [r["diastolic"] for r in bp_hist], marker="s", markersize=3.5, color="#448aff", lw=1.8, label="Dia")
        bp_ax.set_xticks(list(bx)[::max(1, len(bp_hist)//5)])
        bp_ax.set_xticklabels([r["timestamp"][5:10] for r in bp_hist][::max(1, len(bp_hist)//5)], fontsize=6.5)
        bp_ax.legend(facecolor="#0f172a", edgecolor="none", labelcolor="#ffffff", fontsize=6.5)
    else:
        bp_ax.text(0.5, 0.5, "No BP readings in period", color="#94a3b8", ha="center", va="center", fontsize=8, transform=bp_ax.transAxes)

    # Bottom Row: Left = Daily Steps Bar Chart Widget | Right = Weight & Cardio Trajectory Widget
    _draw_rounded_widget(bg_ax, 0.03, 0.055, 0.455, 0.265, facecolor="#151b26", edgecolor="#00e5ff", lw=1.4, alpha=0.90)
    bg_ax.text(0.05, 0.295, "DAILY STEPS ACTIVITY CLOCK", color="#00e5ff", fontsize=9.5, fontweight="bold", zorder=3)
    st_ax = fig.add_axes([0.075, 0.088, 0.39, 0.185], zorder=4)
    st_ax.set_facecolor("#0f172a")
    st_ax.tick_params(colors="#cbd5e1", labelsize=7)
    for sp in st_ax.spines.values():
        sp.set_color("#334155")
    st_ax.grid(True, color="#334155", linestyle="--", linewidth=0.5, alpha=0.5)
    st_hist = stats["raw_act"][-12:]
    if st_hist:
        sx = range(len(st_hist))
        st_ax.bar(sx, [r["steps"] for r in st_hist], color="#00e5ff", alpha=0.85, width=0.55)
        st_ax.set_xticks(list(sx)[::max(1, len(st_hist)//5)])
        st_ax.set_xticklabels([r["date_str"][5:10] for r in st_hist][::max(1, len(st_hist)//5)], fontsize=6.5)
    else:
        st_ax.text(0.5, 0.5, "No step records in period", color="#94a3b8", ha="center", va="center", fontsize=8, transform=st_ax.transAxes)

    _draw_rounded_widget(bg_ax, 0.515, 0.055, 0.455, 0.265, facecolor="#151b26", edgecolor="#69f0ae", lw=1.4, alpha=0.90)
    bg_ax.text(0.535, 0.295, "BODY WEIGHT & PROJECTION CURVE (kg)", color="#69f0ae", fontsize=9.5, fontweight="bold", zorder=3)
    wt_ax = fig.add_axes([0.555, 0.088, 0.395, 0.185], zorder=4)
    wt_ax.set_facecolor("#0f172a")
    wt_ax.tick_params(colors="#cbd5e1", labelsize=7)
    for sp in wt_ax.spines.values():
        sp.set_color("#334155")
    wt_ax.grid(True, color="#334155", linestyle="--", linewidth=0.5, alpha=0.5)
    wt_hist = [r for r in stats["raw_vit"] if r["metric_type"] == "Weight"][-12:]
    if wt_hist:
        wx = range(len(wt_hist))
        wt_ax.plot(wx, [r["value"] for r in wt_hist], marker="o", markersize=3.5, color="#69f0ae", lw=2.0)
        wt_ax.set_xticks(list(wx)[::max(1, len(wt_hist)//5)])
        wt_ax.set_xticklabels([r["timestamp"][5:10] for r in wt_hist][::max(1, len(wt_hist)//5)], fontsize=6.5)
    else:
        wt_ax.text(0.5, 0.5, "No weight readings in period", color="#94a3b8", ha="center", va="center", fontsize=8, transform=wt_ax.transAxes)

    bg_ax.text(0.50, 0.024, "Shonga Health Tracker  •  Executive Graphical Dashboard  •  Detailed Side-by-Side Logs Follow on Page 2+", color="#64748b", fontsize=7.5, ha="center", zorder=3)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_picture(buf, width=Inches(7.35))

def _add_styled_table(container, headers, rows, font_size: float = 8.5, max_rows: int = 24):
    tbl = container.add_table(rows=1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = tbl.rows[0].cells[i]
        _shade_cell(cell, "162032")
        _set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(font_size)
        run.font.color.rgb = RGBColor(0x00, 0xE5, 0xFF)

    if not rows:
        row_cells = tbl.add_row().cells
        _set_cell_margins(row_cells[0], top=60, bottom=60, left=85, right=85)
        p = row_cells[0].paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run("No records in period")
        r.font.size = Pt(font_size)
        r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
        return tbl

    display_rows = rows[-max_rows:] if len(rows) > max_rows else rows
    for idx, row in enumerate(display_rows):
        cells = tbl.add_row().cells
        bg = "F8FAFC" if idx % 2 == 0 else "EEF2F6"
        for i, val in enumerate(row):
            _shade_cell(cells[i], bg)
            _set_cell_margins(cells[i], top=50, bottom=50, left=80, right=80)
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.font.size = Pt(font_size)
            r.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    return tbl
def _render_chart_into_cell(cell, title: str, dates: list[str], vals_a: list[float], vals_b: list[float] | None,
                            label_a: str, label_b: str, days: int, color_a: str = "#00838f",
                            color_b: str = "#1565c0", agg_mode: str = "sum"):
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    if not dates or not vals_a:
        r = p.add_run(f"[No data points to chart {title}]")
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
        return

    fig, ax = plt.subplots(figsize=(4.3, 2.75), dpi=160)
    fig.patch.set_facecolor("#0F172A")
    ax.set_facecolor("#162032")
    ax.tick_params(colors="#CBD5E1", labelsize=8)
    for sp in ax.spines.values():
        sp.set_color("#334155")
    ax.grid(True, color="#334155", linestyle="--", linewidth=0.6, alpha=0.6)

    if days > 365:
        by_yr, by_yr_b = defaultdict(list), defaultdict(list)
        for idx, d in enumerate(dates):
            yr = d[:4]
            by_yr[yr].append(vals_a[idx])
            if vals_b:
                by_yr_b[yr].append(vals_b[idx])
        yrs = sorted(by_yr.keys())
        ya = [round(sum(by_yr[y]) if agg_mode == "sum" else sum(by_yr[y]) / len(by_yr[y]), 1) for y in yrs]
        x = range(len(yrs))
        ax.bar([i - 0.16 for i in x] if vals_b else x, ya, width=0.34 if vals_b else 0.48, color=color_a, label=label_a)
        if vals_b:
            yb = [round(sum(by_yr_b[y]) / len(by_yr_b[y]), 1) for y in yrs]
            ax.bar([i + 0.16 for i in x], yb, width=0.34, color=color_b, label=label_b)
        ax.set_xticks(list(x))
        ax.set_xticklabels(yrs, color="#E2E8F0")
    else:
        x = range(len(dates))
        ax.plot(x, vals_a, marker="o", markersize=4, linewidth=2.0, color=color_a, label=label_a)
        if vals_b:
            ax.plot(x, vals_b, marker="s", markersize=4, linewidth=2.0, color=color_b, label=label_b)
        else:
            ax.fill_between(x, vals_a, min(vals_a) * 0.94, color=color_a, alpha=0.18)
        step = max(1, len(dates) // 8)
        ax.set_xticks(list(x)[::step])
        ax.set_xticklabels([d[5:10] for d in dates][::step], rotation=25, ha="right", fontsize=7.5, color="#E2E8F0")

    ax.set_title(title, color="#00E5FF", fontsize=10, fontweight="bold", pad=8)
    if vals_b:
        ax.legend(facecolor="#0F172A", edgecolor="none", labelcolor="#F8FAFC", fontsize=8)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    run = p.add_run()
    run.add_picture(buf, width=Inches(3.6))

def _add_side_by_side_element(doc, heading: str, accent_hex: str, summary_note: str,
                               headers: list[str], rows: list[list], chart_title: str,
                               dates: list[str], vals_a: list[float], vals_b: list[float] | None,
                               label_a: str, label_b: str, days: int,
                               color_a: str, color_b: str = "#448aff", agg_mode: str = "sum"):
    h_tbl = doc.add_table(rows=1, cols=1)
    h_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    h_cell = h_tbl.rows[0].cells[0]
    h_cell.width = Inches(7.3)
    _shade_cell(h_cell, "131B2E")
    _set_cell_margins(h_cell, top=75, bottom=75, left=120, right=120)
    hp = h_cell.paragraphs[0]
    hp.paragraph_format.space_before = Pt(0)
    hp.paragraph_format.space_after = Pt(2)
    hr = hp.add_run(heading)
    hr.bold = True
    hr.font.size = Pt(12.5)
    hr.font.color.rgb = RGBColor.from_string(accent_hex)

    np = h_cell.add_paragraph()
    np.paragraph_format.space_before = Pt(0)
    np.paragraph_format.space_after = Pt(0)
    nr = np.add_run(summary_note)
    nr.font.size = Pt(9)
    nr.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)

    grid = doc.add_table(rows=1, cols=2)
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    _clear_table_borders(grid)
    left_cell = grid.rows[0].cells[0]
    right_cell = grid.rows[0].cells[1]
    left_cell.width = Inches(3.55)
    right_cell.width = Inches(3.75)
    left_cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
    right_cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
    _set_cell_margins(left_cell, top=20, bottom=20, left=0, right=70)
    _set_cell_margins(right_cell, top=20, bottom=20, left=70, right=0)

    left_cell.paragraphs[0].paragraph_format.space_after = Pt(2)
    lt = left_cell.paragraphs[0].add_run("Recorded Data Log")
    lt.bold = True
    lt.font.size = Pt(9.5)
    lt.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
    _add_styled_table(left_cell, headers, rows, font_size=8.0, max_rows=20)

    _render_chart_into_cell(
        right_cell, chart_title, dates, vals_a, vals_b,
        label_a, label_b, days, color_a, color_b, agg_mode
    )
def export_word_report(user: dict, range_label: str = "1 Month") -> str:
    days = RANGE_DAYS.get(range_label, 30)
    stats = compute_period_analytics(user, days)
    ai = generate_ai_narratives(stats)
    height_m = stats["height_cm"] / 100.0

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.45)
        sec.bottom_margin = Inches(0.45)
        sec.left_margin = Inches(0.55)
        sec.right_margin = Inches(0.55)

    # ==================== PAGE 1: GRAPHICAL APP DASHBOARD ====================
    _render_graphical_dashboard_page(doc, stats, range_label)

    # ==================== PAGE 2+: SIDE-BY-SIDE TABLES & GRAPHS ====================
    doc.add_page_break()
    act = stats["raw_act"]
    _add_side_by_side_element(
        doc, "1. Daily Steps & Ambulatory Distance", "00E5FF", ai["elements"]["steps"],
        ["Date", "Steps", "Dist (km)", "Burn (kcal)"],
        [[r["date_str"], f"{r['steps']:,}", f"{r['dist_km']:.2f}", f"{r['kcal_burned']:.0f}"] for r in act],
        "Daily Steps Trajectory", [r["date_str"] for r in act], [float(r["steps"]) for r in act], None,
        "Steps", "", days, "#00acc1", agg_mode="sum"
    )

    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    wrk = stats["raw_wrk"]
    _add_side_by_side_element(
        doc, "2. Structured Workouts & Exercise (Polaroid Boost)", "FF9100", ai["elements"]["exercise"],
        ["Date", "Exercise", "Dur", "kcal", "Steps"],
        [[r["date_str"], r["exercise_type"], f"{r['duration_min']:.0f}m", f"{r['calories']:.0f}", f"{r['steps']:,}"] for r in wrk],
        "Workout Energy Burn (kcal)", [r["date_str"] for r in wrk], [float(r["calories"]) for r in wrk], None,
        "Calories (kcal)", "", days, "#ff9100", agg_mode="sum"
    )

    doc.add_page_break()
    slp = stats["raw_slp"]
    _add_side_by_side_element(
        doc, "3. Sleep Duration & Recovery", "B388FF", ai["elements"]["sleep"],
        ["Date", "Bed - Wake", "Hours", "Quality"],
        [[r["date_str"], f"{r['bed_time']}-{r['wake_time']}", f"{r['sleep_hrs']:.1f}h", r["quality"]] for r in slp],
        "Nightly Sleep Recovery (hrs)", [r["date_str"] for r in slp], [float(r["sleep_hrs"]) for r in slp], None,
        "Sleep (hrs)", "", days, "#b388ff", agg_mode="avg"
    )

    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    bp = stats["raw_bp"]
    _add_side_by_side_element(
        doc, "4. Blood Pressure Monitoring", "FF5252", ai["elements"]["bp"],
        ["Date/Time", "BP (mmHg)", "Pulse", "Context"],
        [[r["timestamp"][:16].replace("T", " "), f"{r['systolic']}/{r['diastolic']}", f"{r['pulse'] or '--'}", r["context"]] for r in bp],
        "Systolic & Diastolic BP (mmHg)", [r["timestamp"][:16] for r in bp],
        [float(r["systolic"]) for r in bp], [float(r["diastolic"]) for r in bp],
        "Systolic", "Diastolic", days, "#ff5252", "#448aff", agg_mode="avg"
    )

    doc.add_page_break()
    hr_rows = [r for r in stats["raw_vit"] if r["metric_type"] in ("Resting HR", "HR", "Heart Rate")]
    _add_side_by_side_element(
        doc, "5. Heart Rate & Oxygen Saturation (SpO2)", "1DE9B6", ai["elements"]["cardio"],
        ["Date/Time", "Metric", "Value"],
        [[r["timestamp"][:16].replace("T", " "), r["metric_type"], f"{int(round(r['value']))}"] for r in stats["raw_vit"] if r["metric_type"] in ("Resting HR", "HR", "Heart Rate", "SpO2")],
        "Heart Rate Trend (bpm)", [r["timestamp"][:16] for r in hr_rows], [float(r["value"]) for r in hr_rows], None,
        "Heart Rate (bpm)", "", days, "#1de9b6", agg_mode="avg"
    )

    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    wt_rows = [r for r in stats["raw_vit"] if r["metric_type"] == "Weight"]
    _add_side_by_side_element(
        doc, "6. Body Weight & BMI Trajectory", "69F0AE", ai["elements"]["weight"],
        ["Date/Time", "Weight", "BMI"],
        [[r["timestamp"][:16].replace("T", " "), f"{r['value']:.1f} kg", f"{r['value'] / (height_m ** 2):.1f}"] for r in wt_rows],
        "Body Weight Trajectory (kg)", [r["timestamp"][:10] for r in wt_rows], [float(r["value"]) for r in wt_rows], None,
        "Weight (kg)", "", days, "#69f0ae", agg_mode="avg"
    )

    doc.add_page_break()
    meals = stats["raw_meals"]
    _add_side_by_side_element(
        doc, "7. Nutrition & Daily Calorie Intake", "FFD54F", ai["elements"]["nutrition"],
        ["Date/Time", "Food Item", "Grams", "kcal"],
        [[r["timestamp"][:16].replace("T", " "), r["food_name"], f"{r['grams']:.0f}g", f"{r['kcal']:.0f}"] for r in meals],
        "Meal Energy Intake (kcal)", [r["timestamp"][:10] for r in meals], [float(r["kcal"]) for r in meals], None,
        "Calories (kcal)", "", days, "#ffd54f", agg_mode="sum"
    )

    # ==================== FINAL PAGE: INTERNATIONAL GUIDELINE AI ASSESSMENT ====================
    doc.add_page_break()
    g_hdr = doc.add_table(rows=1, cols=1)
    g_hdr.alignment = WD_TABLE_ALIGNMENT.CENTER
    gc = g_hdr.rows[0].cells[0]
    gc.width = Inches(7.3)
    _shade_cell(gc, "0E1420")
    _set_cell_margins(gc, top=110, bottom=110, left=150, right=150)
    gp = gc.paragraphs[0]
    gp.paragraph_format.space_after = Pt(2)
    gr = gp.add_run("AI CLINICAL HEALTH ASSESSMENT & INTERNATIONAL GUIDELINE BENCHMARK")
    gr.bold = True
    gr.font.size = Pt(13)
    gr.font.color.rgb = RGBColor(0x00, 0xE5, 0xFF)
    gp2 = gc.add_paragraph()
    gp2.paragraph_format.space_after = Pt(0)
    gr2 = gp2.add_run("Evaluated against WHO Physical Activity & BMI Standards, ESC/ESH & AHA Hypertension Guidelines, and AASM Sleep Criteria")
    gr2.font.size = Pt(8.5)
    gr2.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)

    doc.add_paragraph().paragraph_format.space_after = Pt(4)
    _add_styled_table(
        doc,
        ["Clinical Domain & Guideline", "International Target", "Patient Result", "Status"],
        stats["guideline_rows"],
        font_size=8.5,
        max_rows=10
    )

    h_ai = doc.add_paragraph()
    h_ai.paragraph_format.space_before = Pt(10)
    h_ai.paragraph_format.space_after = Pt(4)
    rai = h_ai.add_run("AI Physician Synthesis & Recommended Improvements")
    rai.bold = True
    rai.font.size = Pt(12)
    rai.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    ai_box = doc.add_table(rows=1, cols=1)
    ai_box.alignment = WD_TABLE_ALIGNMENT.CENTER
    ac = ai_box.rows[0].cells[0]
    ac.width = Inches(7.3)
    _shade_cell(ac, "F1F5F9")
    _set_cell_borders(ac, color="0284C7", sz="8")
    _set_cell_margins(ac, top=110, bottom=110, left=140, right=140)
    ap = ac.paragraphs[0]
    ap.paragraph_format.space_after = Pt(0)
    ar = ap.add_run(ai["summary"])
    ar.font.size = Pt(9.5)
    ar.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    p_disc = doc.add_paragraph()
    p_disc.paragraph_format.space_before = Pt(8)
    rd = p_disc.add_run(f"Developed by Dr M Shonga — Shonga Health Suite.\n{ai['disclaimer']}")
    rd.italic = True
    rd.font.size = Pt(8)
    rd.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    out_dir = os.path.expanduser("~/Documents")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"Shonga_Health_Report_{datetime.date.today().isoformat()}.docx")
    doc.save(out_path)
    return out_path
