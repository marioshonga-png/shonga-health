# Shonga Health Suite

A comprehensive, offline-first personal health, vitals, nutrition, and medication desktop tracker built with Python and PySide6 for Fedora Linux.

## Key Features
- **Goals Dashboard-in-a-Dashboard:** Live circular progress wheels for Weight, Blood Pressure, Sleep, Dietary Calories, Exercise Duration, and Active Burn.
- **Blood Pressure & Medication Response Tracking:** Log blood pressure readings (with monitor photo EXIF timestamp extraction), manage fixed daily or per-day medication schedules (with OpenFDA & South African brand catalogs), and visualize medication timing directly on BP graphs via white arrowhead markers.
- **Multi-Ingredient Meal Composer & Fasting Curve:** Compose single timestamped meals from a built-in offline food catalog + OpenFoodFacts auto-caching, plotted over a 24-hour `0 kcal` fasting baseline.
- **Activity, Sedentary Windows & Smartwatch Sync:** Track timestamped step intervals, sedentary gaps, workouts, and sync exports from **Polaroid Boost (Smart-Time Pro)**, Strava, Garmin, and Samsung Health.
- **Clinical Word Report Export & Local AI Coaching:** Export graphical `.docx` reports with international clinical guideline benchmarks and local Ollama health coaching.

## Quick Install on Fedora Linux

### Option 1: Install via RPM (Recommended)
Download the latest `.rpm` from the [Releases](https://github.com) page and run:
```bash
sudo dnf install -y ./shonga-health-1.0-*.rpm
shonga-health
```

### Option 2: Install from Source
```bash
git clone https://github.com/marioshonga-png/shonga-health.git
cd shonga-health
./install.sh
shonga-health
```
