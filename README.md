# HitBullseye Trainer Attendance System

Selfie + GPS based attendance — FastAPI + MongoDB + Vanilla HTML

## Features
- Trainer selfie with GPS location + timestamp watermark on photo
- Free punch-in anytime (no fixed slots)
- Admin can schedule slots — trainer gets them in their dashboard
- Admin dashboard: live feed, filters, CSV export, photo viewer with Google Maps link
- JWT auth — separate trainer and admin logins
- Photos stored on disk with tamper-proof watermark

## Quick Start (Docker — Recommended)

```bash
git clone / copy this folder
cd attendance-system
docker-compose up --build
```

Open: http://localhost:8000

**Default admin login:** `admin` / `admin123`
Change this immediately in production!

---

## Manual Setup (No Docker)

### Requirements
- Python 3.10+
- MongoDB running locally

```bash
cd backend
pip install -r requirements.txt

# Run server
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

MongoDB must be running at `mongodb://localhost:27017`

---

## Usage

### Admin
1. Login at `/` with admin credentials
2. Go to **Trainers** → Add trainer (name, username, password, university)
3. Go to **Schedules** → Assign time slots to trainers for any date
4. **Dashboard** → See live attendance feed, photos, GPS locations
5. **Attendance** → Filter by date/trainer, export CSV

### Trainer
1. Login at `/` with trainer credentials
2. **Punch In tab** → Click "Camera Kholo" → Allow camera + GPS → Take selfie → Submit
3. **My Schedule tab** → See today's assigned slots → Click any slot to punch in for it
4. Can punch in multiple times (free) — no fixed slot restrictions

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/login | Login |
| GET | /api/admin/trainers | List trainers |
| POST | /api/admin/trainers | Create trainer |
| DELETE | /api/admin/trainers/{id} | Delete trainer |
| GET | /api/admin/schedules | List schedules |
| POST | /api/admin/schedules | Create schedule |
| DELETE | /api/admin/schedules/{id} | Delete schedule |
| GET | /api/trainer/schedules | My today's schedules |
| POST | /api/attendance/punch | Mark attendance |
| GET | /api/admin/attendance | All attendance records |
| GET | /api/admin/attendance/today-summary | Today's stats |

---

## Production Deployment

1. Change `SECRET_KEY` in docker-compose.yml
2. Set up HTTPS (use nginx + certbot)
3. Use proper MongoDB password auth
4. Set `MONGO_URL` env var accordingly

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| MONGO_URL | mongodb://localhost:27017 | MongoDB connection |
| SECRET_KEY | hitbullseye-... | JWT signing key (CHANGE THIS) |
