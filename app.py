from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from typing import List, Optional
from contextlib import closing
import joblib
import pyodbc
import os
os.environ["ODBCSYSINI"] = os.path.expanduser("~")
os.environ["ODBCINSTINI"] = ".odbcinst.ini"
import numpy as np

# =========================================================
# APP CONFIG
# =========================================================
app = FastAPI(
    title="AI Medical Appointment + System Checker",
    version="1.0.0",
    description="AI-powered medical specialty recommendation and appointment booking system."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static + templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# =========================================================
# SYSTEM CONFIG
# =========================================================
MODEL_PATH = "medical_specialty_model.joblib"

# SQL Server config
DB_DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")
DB_SERVER = os.getenv("DB_SERVER", "localhost")
DB_NAME = os.getenv("DB_NAME", "medical_ai")
DB_USER = os.getenv("DB_USER", "sa")
DB_PASSWORD = os.getenv("DB_PASSWORD", "YourStrongPassword123!")

# Nếu DB lỗi thì app vẫn chạy
SAFE_DB_MODE = True

DANGER_KEYWORDS = [
    "khó thở",
    "đau ngực",
    "ngất",
    "liệt",
    "chảy máu nhiều",
    "co giật",
    "mất ý thức",
    "khó nói",
    "đau đầu dữ dội"
]

# =========================================================
# LOAD AI MODEL
# =========================================================
try:
    model = joblib.load(MODEL_PATH)
except Exception as e:
    raise RuntimeError(f"Không thể load model từ '{MODEL_PATH}': {e}")

# =========================================================
# REQUEST / RESPONSE MODELS
# =========================================================
class PredictRequest(BaseModel):
    symptom: str = Field(..., min_length=2, description="Mô tả triệu chứng bằng tiếng Việt")

class PredictionItem(BaseModel):
    specialty: str
    score: float

class DoctorResponse(BaseModel):
    doctor_id: int
    doctor_name: str
    department: str
    phone: Optional[str] = None
    email: Optional[str] = None

class PredictResponse(BaseModel):
    symptom: str
    predicted_specialty: str
    warning: Optional[str] = None
    top_predictions: List[PredictionItem]
    recommended_doctors: List[DoctorResponse]

class SlotResponse(BaseModel):
    slot_id: int
    slot_start: str
    slot_end: str

class AppointmentRequest(BaseModel):
    patient_name: str = Field(..., min_length=2)
    patient_phone: str = Field(..., min_length=8)
    doctor_id: int
    slot_id: int

class AppointmentResponse(BaseModel):
    message: str
    appointment_id: int
    patient_name: str
    patient_phone: str
    doctor_id: int
    slot_id: int
    status: str

# =========================================================
# DATABASE HELPERS
# =========================================================
def get_connection():
    """
    Tạo kết nối DB khi cần.
    Không connect lúc startup để tránh app chết ngay nếu DB lỗi.
    """
    conn_str = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        f"DATABASE={DB_NAME};"
        f"UID={DB_USER};"
        f"PWD={DB_PASSWORD};"
        f"Encrypt=no;"
        f"TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, timeout=5)

def handle_db_exception(prefix: str, error: Exception):
    """
    Nếu SAFE_DB_MODE=True thì không làm app chết,
    chỉ in lỗi và cho endpoint trả rỗng / lỗi mềm.
    """
    print(f"{prefix}: {error}")
    if not SAFE_DB_MODE:
        raise HTTPException(status_code=500, detail=f"{prefix}: {error}")

def get_doctors_by_department(department_name: str) -> List[DoctorResponse]:
    try:
        with closing(get_connection()) as conn:
            cursor = conn.cursor()
            query = """
                SELECT d.id, d.full_name, dep.name, d.phone, d.email
                FROM dbo.doctors d
                JOIN dbo.departments dep
                    ON d.department_id = dep.id
                WHERE dep.name = ?
                ORDER BY d.full_name
            """
            cursor.execute(query, department_name)
            rows = cursor.fetchall()

            doctors = []
            for row in rows:
                doctors.append(
                    DoctorResponse(
                        doctor_id=row[0],
                        doctor_name=row[1],
                        department=row[2],
                        phone=row[3],
                        email=row[4]
                    )
                )
            return doctors
    except Exception as e:
        handle_db_exception("Lỗi lấy danh sách bác sĩ", e)
        return []

def get_slots_by_doctor(doctor_id: int) -> List[SlotResponse]:
    try:
        with closing(get_connection()) as conn:
            cursor = conn.cursor()
            query = """
                SELECT id, slot_start, slot_end
                FROM dbo.doctor_slots
                WHERE doctor_id = ?
                  AND is_booked = 0
                ORDER BY slot_start
            """
            cursor.execute(query, doctor_id)
            rows = cursor.fetchall()

            slots = []
            for row in rows:
                slots.append(
                    SlotResponse(
                        slot_id=row[0],
                        slot_start=str(row[1]),
                        slot_end=str(row[2])
                    )
                )
            return slots
    except Exception as e:
        handle_db_exception("Lỗi lấy lịch trống", e)
        return []

def book_appointment_to_db(patient_name: str, patient_phone: str, doctor_id: int, slot_id: int) -> int:
    try:
        with closing(get_connection()) as conn:
            cursor = conn.cursor()

            # kiểm tra slot hợp lệ và còn trống
            check_query = """
                SELECT COUNT(*)
                FROM dbo.doctor_slots
                WHERE id = ?
                  AND doctor_id = ?
                  AND is_booked = 0
            """
            cursor.execute(check_query, slot_id, doctor_id)
            count = cursor.fetchone()[0]

            if count == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Khung giờ không hợp lệ hoặc đã được đặt."
                )

            # insert appointment
            insert_query = """
                INSERT INTO dbo.appointments
                    (patient_name, patient_phone, doctor_id, slot_id, status, created_at)
                OUTPUT INSERTED.id
                VALUES (?, ?, ?, ?, ?, GETDATE())
            """
            cursor.execute(
                insert_query,
                patient_name,
                patient_phone,
                doctor_id,
                slot_id,
                "booked"
            )
            appointment_id = cursor.fetchone()[0]

            # update slot
            update_slot_query = """
                UPDATE dbo.doctor_slots
                SET is_booked = 1
                WHERE id = ?
            """
            cursor.execute(update_slot_query, slot_id)

            conn.commit()
            return appointment_id

    except HTTPException:
        raise
    except Exception as e:
        handle_db_exception("Lỗi đặt lịch", e)
        raise HTTPException(status_code=500, detail="Không thể đặt lịch do lỗi cơ sở dữ liệu.")

def get_appointments_by_phone_from_db(phone: str):
    try:
        with closing(get_connection()) as conn:
            cursor = conn.cursor()
            query = """
                SELECT
                    a.id,
                    a.patient_name,
                    a.patient_phone,
                    d.full_name,
                    dep.name,
                    s.slot_start,
                    s.slot_end,
                    a.status,
                    a.created_at
                FROM dbo.appointments a
                JOIN dbo.doctors d ON a.doctor_id = d.id
                JOIN dbo.departments dep ON d.department_id = dep.id
                JOIN dbo.doctor_slots s ON a.slot_id = s.id
                WHERE a.patient_phone = ?
                ORDER BY a.created_at DESC
            """
            cursor.execute(query, phone)
            rows = cursor.fetchall()

            results = []
            for row in rows:
                results.append({
                    "appointment_id": row[0],
                    "patient_name": row[1],
                    "patient_phone": row[2],
                    "doctor_name": row[3],
                    "department": row[4],
                    "slot_start": str(row[5]),
                    "slot_end": str(row[6]),
                    "status": row[7],
                    "created_at": str(row[8])
                })
            return results
    except Exception as e:
        handle_db_exception("Lỗi lấy lịch hẹn", e)
        return []

# =========================================================
# AI HELPERS
# =========================================================
def get_warning(symptom: str) -> Optional[str]:
    symptom_lower = symptom.lower()
    for keyword in DANGER_KEYWORDS:
        if keyword in symptom_lower:
            return "⚠ Có dấu hiệu nguy hiểm. Vui lòng đến cơ sở y tế gần nhất hoặc gọi cấp cứu."
    return None

def get_model_classes() -> List[str]:
    if hasattr(model, "classes_"):
        return list(model.classes_)
    if hasattr(model, "named_steps"):
        clf = model.named_steps.get("clf")
        if clf is not None and hasattr(clf, "classes_"):
            return list(clf.classes_)
    return []

def softmax(scores):
    arr = np.array(scores, dtype=float)
    arr = arr - np.max(arr)
    exp_arr = np.exp(arr)
    return exp_arr / np.sum(exp_arr)

def get_top_predictions(text: str, top_k: int = 3) -> List[PredictionItem]:
    classes = get_model_classes()

    # predict_proba nếu có
    if hasattr(model, "predict_proba") and classes:
        probs = model.predict_proba([text])[0]
        top_idx = np.argsort(probs)[::-1][:top_k]
        return [
            PredictionItem(specialty=classes[i], score=float(round(probs[i], 4)))
            for i in top_idx
        ]

    # decision_function fallback
    if hasattr(model, "decision_function") and classes:
        scores = model.decision_function([text])

        if len(np.array(scores).shape) == 1:
            probs = softmax(scores)
        else:
            probs = softmax(scores[0])

        top_idx = np.argsort(probs)[::-1][:top_k]
        return [
            PredictionItem(specialty=classes[i], score=float(round(probs[i], 4)))
            for i in top_idx
        ]

    # fallback đơn giản
    pred = model.predict([text])[0]
    return [PredictionItem(specialty=pred, score=1.0)]

# =========================================================
# WEB ROUTES
# =========================================================
@app.get("/", response_class=HTMLResponse)
def homepage(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

# =========================================================
# API ROUTES
# =========================================================
@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/predict", response_model=PredictResponse)
def predict_symptom(data: PredictRequest):
    symptom = data.symptom.strip()

    if not symptom:
        raise HTTPException(status_code=400, detail="Triệu chứng không được để trống.")

    try:
        prediction = model.predict([symptom])[0]
        warning = get_warning(symptom)
        top_predictions = get_top_predictions(symptom, top_k=3)
        doctors = get_doctors_by_department(prediction)

        return PredictResponse(
            symptom=symptom,
            predicted_specialty=prediction,
            warning=warning,
            top_predictions=top_predictions,
            recommended_doctors=doctors
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi dự đoán AI: {e}")

@app.get("/doctors", response_model=List[DoctorResponse])
def get_doctors(department: str):
    department = department.strip()
    if not department:
        raise HTTPException(status_code=400, detail="Thiếu tên chuyên khoa.")
    return get_doctors_by_department(department)

@app.get("/slots/{doctor_id}", response_model=List[SlotResponse])
def get_slots(doctor_id: int):
    return get_slots_by_doctor(doctor_id)

@app.post("/book-appointment", response_model=AppointmentResponse)
def book_appointment(data: AppointmentRequest):
    appointment_id = book_appointment_to_db(
        patient_name=data.patient_name,
        patient_phone=data.patient_phone,
        doctor_id=data.doctor_id,
        slot_id=data.slot_id
    )

    return AppointmentResponse(
        message="Đặt lịch thành công.",
        appointment_id=appointment_id,
        patient_name=data.patient_name,
        patient_phone=data.patient_phone,
        doctor_id=data.doctor_id,
        slot_id=data.slot_id,
        status="booked"
    )

@app.get("/appointments/by-phone")
def get_appointments_by_phone(phone: str):
    phone = phone.strip()
    if not phone:
        raise HTTPException(status_code=400, detail="Thiếu số điện thoại.")
    results = get_appointments_by_phone_from_db(phone)
    return {
        "phone": phone,
        "appointments": results
    }