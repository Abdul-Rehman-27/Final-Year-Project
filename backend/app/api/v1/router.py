from fastapi import APIRouter

from app.api.v1.routes import admin_module, auth, chatbot, chatbot_admin, evaluation, phone_bridge, phone_scanner, reception

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(chatbot.router)
api_router.include_router(chatbot_admin.router)
api_router.include_router(evaluation.router)
api_router.include_router(admin_module.router)
api_router.include_router(reception.router)
api_router.include_router(phone_scanner.router)
api_router.include_router(phone_bridge.router)
from app.api.v1.routes import doctor
api_router.include_router(doctor.router)
from app.api.v1.routes import patient
api_router.include_router(patient.router)
from app.api.v1.routes import doctor_followups, doctor_scheduling, patient_changes, patient_followups
api_router.include_router(doctor_scheduling.router)
api_router.include_router(patient_changes.router)
api_router.include_router(doctor_followups.router)
api_router.include_router(patient_followups.router)
from app.api.v1.routes import doctor_allergies
api_router.include_router(doctor_allergies.router)
from app.api.v1.routes import system_health
api_router.include_router(system_health.router)
from app.api.v1.routes import doctor_diagnoses
api_router.include_router(doctor_diagnoses.router)
