from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timedelta
import jwt
import bcrypt
import base64
import os
import uuid
from pathlib import Path
import pytz

IST = pytz.timezone("Asia/Kolkata")
app = FastAPI(title="HitBullseye Attendance System")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
SECRET_KEY = os.getenv("SECRET_KEY", "hitbullseye-secret-2024-change-this")
ALGORITHM = "HS256"

client = AsyncIOMotorClient(MONGO_URL)
db = client["hitbullseye"]

PHOTOS_DIR = Path("photos")
PHOTOS_DIR.mkdir(exist_ok=True)
AADHAAR_DIR = Path("aadhaar")
AADHAAR_DIR.mkdir(exist_ok=True)

app.mount("/photos", StaticFiles(directory="photos"), name="photos")
app.mount("/aadhaar", StaticFiles(directory="aadhaar"), name="aadhaar")

# ── Models ────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str

class TrainerCreate(BaseModel):
    name: str
    username: str
    password: str
    university: str
    phone: Optional[str] = ""

class ScheduleCreate(BaseModel):
    trainer_id: str
    date: str
    slot_label: str
    slot_time: str

class AttendanceSubmit(BaseModel):
    photo_base64: str
    latitude: float
    longitude: float
    accuracy: float
    schedule_id: Optional[str] = None
    slot_label: Optional[str] = "Manual Check-in"

class LocationUpdate(BaseModel):
    latitude: float
    longitude: float
    accuracy: float

class AadhaarUpload(BaseModel):
    aadhaar_base64: str
    aadhaar_back_base64: Optional[str] = None

# ── Auth helpers ──────────────────────────────────────────────────────────────

security = HTTPBearer()

def create_token(data: dict, role: str):
    payload = {**data, "role": role, "exp": datetime.utcnow() + timedelta(days=7)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token: str):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

async def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    return decode_token(creds.credentials)

async def admin_required(user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

async def trainer_required(user=Depends(get_current_user)):
    if user.get("role") not in ("trainer", "admin"):
        raise HTTPException(status_code=403, detail="Trainer access required")
    return user

def hash_pw(pw): return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
def verify_pw(pw, hashed): return bcrypt.checkpw(pw.encode(), hashed.encode())

def save_b64(b64_str: str, directory: Path) -> str:
    filename = f"{uuid.uuid4()}.jpg"
    img = b64_str.split(",")[1] if "," in b64_str else b64_str
    with open(directory / filename, "wb") as f:
        f.write(base64.b64decode(img))
    return filename

# ── Startup ───────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    if not await db.users.find_one({"username": "admin"}):
        await db.users.insert_one({
            "_id": str(uuid.uuid4()), "username": "admin",
            "password": hash_pw("admin123"), "role": "admin",
            "name": "Admin", "created_at": datetime.now(IST).isoformat()
        })

# ── Auth ──────────────────────────────────────────────────────────────────────

@app.post("/api/login")
async def login(req: LoginRequest):
    user = await db.users.find_one({"username": req.username})
    if not user or not verify_pw(req.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_token({"user_id": user["_id"], "username": user["username"], "name": user.get("name","")}, user["role"])
    return {
        "token": token, "role": user["role"],
        "name": user.get("name",""), "user_id": user["_id"],
        "aadhaar_uploaded": user.get("aadhaar_uploaded", False)
    }

# ── Aadhaar Upload ────────────────────────────────────────────────────────────

@app.post("/api/trainer/aadhaar")
async def upload_aadhaar(data: AadhaarUpload, user=Depends(trainer_required)):
    trainer = await db.users.find_one({"_id": user["user_id"]})
    if not trainer:
        raise HTTPException(404, "Trainer not found")
    if trainer.get("aadhaar_uploaded"):
        return {"message": "Already uploaded"}
    front = save_b64(data.aadhaar_base64, AADHAAR_DIR)
    back = save_b64(data.aadhaar_back_base64, AADHAAR_DIR) if data.aadhaar_back_base64 else None
    await db.users.update_one({"_id": user["user_id"]}, {"$set": {
        "aadhaar_uploaded": True, "aadhaar_front": front,
        "aadhaar_back": back, "aadhaar_verified": False,
        "aadhaar_uploaded_at": datetime.now(IST).isoformat()
    }})
    return {"message": "Aadhaar upload ho gaya!"}

# ── Admin: Trainers ───────────────────────────────────────────────────────────

@app.post("/api/admin/trainers")
async def create_trainer(data: TrainerCreate, admin=Depends(admin_required)):
    if await db.users.find_one({"username": data.username}):
        raise HTTPException(400, "Username already exists")
    trainer = {
        "_id": str(uuid.uuid4()), "username": data.username,
        "password": hash_pw(data.password), "role": "trainer",
        "name": data.name, "university": data.university,
        "phone": data.phone, "aadhaar_uploaded": False,
        "aadhaar_verified": False, "created_at": datetime.now(IST).isoformat()
    }
    await db.users.insert_one(trainer)
    trainer.pop("password")
    return trainer

@app.get("/api/admin/trainers")
async def get_trainers(admin=Depends(admin_required)):
    trainers = []
    async for t in db.users.find({"role": "trainer"}):
        t.pop("password", None)
        trainers.append(t)
    return trainers

@app.delete("/api/admin/trainers/{trainer_id}")
async def delete_trainer(trainer_id: str, admin=Depends(admin_required)):
    await db.users.delete_one({"_id": trainer_id})
    return {"message": "Deleted"}

@app.post("/api/admin/trainers/{trainer_id}/verify-aadhaar")
async def verify_aadhaar(trainer_id: str, admin=Depends(admin_required)):
    await db.users.update_one({"_id": trainer_id}, {"$set": {"aadhaar_verified": True}})
    return {"message": "Aadhaar verified"}

# ── Admin: Schedules ──────────────────────────────────────────────────────────

@app.post("/api/admin/schedules")
async def create_schedule(data: ScheduleCreate, admin=Depends(admin_required)):
    trainer = await db.users.find_one({"_id": data.trainer_id})
    if not trainer:
        raise HTTPException(404, "Trainer not found")
    schedule = {
        "_id": str(uuid.uuid4()), "trainer_id": data.trainer_id,
        "trainer_name": trainer["name"], "university": trainer.get("university",""),
        "date": data.date, "slot_label": data.slot_label,
        "slot_time": data.slot_time, "status": "pending",
        "created_at": datetime.now(IST).isoformat()
    }
    await db.schedules.insert_one(schedule)
    return schedule

@app.get("/api/admin/schedules")
async def get_schedules(date: Optional[str]=None, trainer_id: Optional[str]=None, admin=Depends(admin_required)):
    q = {}
    if date: q["date"] = date
    if trainer_id: q["trainer_id"] = trainer_id
    return [s async for s in db.schedules.find(q).sort("slot_time", 1)]

@app.delete("/api/admin/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str, admin=Depends(admin_required)):
    await db.schedules.delete_one({"_id": schedule_id})
    return {"message": "Deleted"}

# ── Trainer: My schedules ─────────────────────────────────────────────────────

@app.get("/api/trainer/schedules")
async def my_schedules(user=Depends(trainer_required)):
    today = datetime.now(IST).strftime("%Y-%m-%d")
    return [s async for s in db.schedules.find({"trainer_id": user["user_id"], "date": today}).sort("slot_time", 1)]

@app.get("/api/trainer/session")
async def my_session(user=Depends(trainer_required)):
    session = await db.sessions.find_one({"trainer_id": user["user_id"], "status": "active"})
    if not session:
        return {"active": False}
    return {"active": True, "session": session}

# ── Check-in ──────────────────────────────────────────────────────────────────

@app.post("/api/attendance/checkin")
async def checkin(data: AttendanceSubmit, user=Depends(trainer_required)):
    now = datetime.now(IST)
    active = await db.sessions.find_one({"trainer_id": user["user_id"], "status": "active"})
    if active:
        raise HTTPException(400, "Pehle checkout karo!")

    photo = save_b64(data.photo_base64, PHOTOS_DIR)
    trainer = await db.users.find_one({"_id": user["user_id"]})
    session_id = str(uuid.uuid4())

    await db.sessions.insert_one({
        "_id": session_id,
        "trainer_id": user["user_id"],
        "trainer_name": user.get("name",""),
        "university": trainer.get("university","") if trainer else "",
        "checkin_photo": photo,
        "checkin_lat": data.latitude, "checkin_lng": data.longitude,
        "checkin_accuracy": data.accuracy,
        "slot_label": data.slot_label or "Manual Check-in",
        "schedule_id": data.schedule_id,
        "checkin_time": now.isoformat(),
        "date": now.strftime("%Y-%m-%d"),
        "status": "active",
        "live_lat": data.latitude, "live_lng": data.longitude,
        "live_updated_at": now.isoformat(),
        "checkout_time": None, "checkout_photo": None, "duration_minutes": None
    })

    if data.schedule_id:
        await db.schedules.update_one({"_id": data.schedule_id}, {"$set": {"status": "active", "session_id": session_id}})

    return {"message": "Check-in ho gaya!", "session_id": session_id, "time": now.strftime("%H:%M:%S")}

# ── Live Location Update ──────────────────────────────────────────────────────

@app.post("/api/trainer/location")
async def update_location(data: LocationUpdate, user=Depends(trainer_required)):
    now = datetime.now(IST)
    session = await db.sessions.find_one({"trainer_id": user["user_id"], "status": "active"})
    if not session:
        return {"message": "No active session"}

    await db.sessions.update_one({"_id": session["_id"]}, {"$set": {
        "live_lat": data.latitude, "live_lng": data.longitude,
        "live_accuracy": data.accuracy, "live_updated_at": now.isoformat()
    }})
    await db.location_history.insert_one({
        "_id": str(uuid.uuid4()), "session_id": session["_id"],
        "trainer_id": user["user_id"], "trainer_name": user.get("name",""),
        "latitude": data.latitude, "longitude": data.longitude,
        "accuracy": data.accuracy, "timestamp": now.isoformat()
    })
    return {"ok": True}

# ── Checkout ──────────────────────────────────────────────────────────────────

@app.post("/api/attendance/checkout")
async def checkout(data: AttendanceSubmit, user=Depends(trainer_required)):
    now = datetime.now(IST)
    session = await db.sessions.find_one({"trainer_id": user["user_id"], "status": "active"})
    if not session:
        raise HTTPException(400, "Koi active session nahi hai")

    checkout_photo = save_b64(data.photo_base64, PHOTOS_DIR)
    checkin_dt = datetime.fromisoformat(session["checkin_time"])
    duration = int((now - checkin_dt).total_seconds() / 60)

    await db.sessions.update_one({"_id": session["_id"]}, {"$set": {
        "status": "completed",
        "checkout_time": now.isoformat(),
        "checkout_photo": checkout_photo,
        "checkout_lat": data.latitude, "checkout_lng": data.longitude,
        "duration_minutes": duration
    }})

    if session.get("schedule_id"):
        await db.schedules.update_one({"_id": session["schedule_id"]}, {"$set": {"status": "done"}})

    return {"message": "Checkout ho gaya!", "duration_minutes": duration, "time": now.strftime("%H:%M:%S")}

# ── Admin: Live map ───────────────────────────────────────────────────────────

@app.get("/api/admin/live")
async def live_trainers(admin=Depends(admin_required)):
    return [s async for s in db.sessions.find({"status": "active"})]

@app.get("/api/admin/sessions")
async def all_sessions(date: Optional[str]=None, trainer_id: Optional[str]=None, admin=Depends(admin_required)):
    q = {}
    if date: q["date"] = date
    if trainer_id: q["trainer_id"] = trainer_id
    return [s async for s in db.sessions.find(q).sort("checkin_time", -1)]

@app.get("/api/admin/location-history/{session_id}")
async def location_history(session_id: str, admin=Depends(admin_required)):
    return [p async for p in db.location_history.find({"session_id": session_id}).sort("timestamp", 1)]

@app.get("/api/admin/aadhaar-pending")
async def aadhaar_pending(admin=Depends(admin_required)):
    trainers = []
    async for t in db.users.find({"role": "trainer", "aadhaar_uploaded": True, "aadhaar_verified": False}):
        t.pop("password", None)
        trainers.append(t)
    return trainers

@app.get("/api/admin/attendance/today-summary")
async def today_summary(admin=Depends(admin_required)):
    today = datetime.now(IST).strftime("%Y-%m-%d")
    total = await db.users.count_documents({"role": "trainer"})
    active = await db.sessions.count_documents({"status": "active"})
    completed = await db.sessions.count_documents({"date": today, "status": "completed"})
    pending_aa = await db.users.count_documents({"role": "trainer", "aadhaar_uploaded": True, "aadhaar_verified": False})
    not_uploaded = await db.users.count_documents({"role": "trainer", "aadhaar_uploaded": False})
    return {
        "total_trainers": total, "active_now": active,
        "completed_today": completed, "pending_aadhaar": pending_aa,
        "aadhaar_not_uploaded": not_uploaded, "date": today
    }

@app.get("/api/admin/attendance")
async def get_attendance(date: Optional[str]=None, trainer_id: Optional[str]=None, admin=Depends(admin_required)):
    q = {}
    if date: q["date"] = date
    if trainer_id: q["trainer_id"] = trainer_id
    return [r async for r in db.attendance.find(q).sort("timestamp", -1)]

# ── Serve frontend ────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_index(): return FileResponse("frontend/index.html")

@app.get("/admin", response_class=HTMLResponse)
async def serve_admin(): return FileResponse("frontend/admin.html")

@app.get("/trainer", response_class=HTMLResponse)
async def serve_trainer(): return FileResponse("frontend/trainer.html")
