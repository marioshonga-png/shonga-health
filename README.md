# Shonga Health Suite

An offline-first personal health, vitals, nutrition, medication, and smartwatch tracking suite built with Python and PySide6 for Fedora Linux.

## Key Features
- **Top Goal Wheels & Custom Goals Manager:** Live circular progress rings across Daily, Monthly, Yearly, and Timed or All-Time Custom goals.
- **Polaroid Boost PA90 Direct BLE Sync:** Syncs steps, intraday step intervals, heart rate, blood pressure, SpO2, recorded workouts, and multi-night sleep stages over BlueZ.
- **Watch-Style Sleep Hypnogram:** Renders timestamped Deep, Light, REM, and Wide Awake sleep stages alongside restorative sleep trends.
- **Strava & Discovery Vitality Bridge:** Two-way OAuth sync that uploads watch workouts and daily step walks to Strava for Discovery Vitality points.
- **Blood Pressure, Medications & Nutrition:** Monitor photo EXIF timestamp parsing, medication response markers on BP graphs, multi-ingredient meal composition, and clinical `.docx` reports.
- **Google Drive Cloud Backup:** 1-click SQLite snapshot and config backup inside Settings plus automated daily `systemd` backups.

## Quick Install on Fedora Linux
```bash
sudo dnf install -y ./shonga-health-1.0-*.rpm
shonga-health
```
