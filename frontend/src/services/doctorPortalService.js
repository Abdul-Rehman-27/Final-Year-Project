import api from "./api.js";
import { loadSession } from "./session.js";
function wrap(err) { const code=err?.response?.data?.detail || (err?.request ? "NETWORK" : "GENERIC"); throw Object.assign(new Error(code),{code,status:err?.response?.status,appointments:err?.response?.data?.appointments}); }
const live = {
  getProfile:()=>api.get("/doctor/profile").then(r=>r.data).catch(wrap), getHospitalInfo:()=>api.get("/doctor/hospital-info").then(r=>r.data).catch(wrap),
  getDashboard:()=>api.get("/doctor/dashboard").then(r=>r.data).catch(wrap), getQueue:()=>api.get("/doctor/queue").then(r=>r.data).catch(wrap), getAppointment:(id)=>api.get(`/doctor/appointments/${id}`).then(r=>r.data).catch(wrap),
  checkIn:(id)=>api.post(`/doctor/appointments/${id}/check-in`).then(r=>r.data).catch(wrap), setVisitStatus:(id,visit_status)=>api.patch(`/doctor/appointments/${id}/visit-status`,{visit_status}).then(r=>r.data).catch(wrap), createPrescription:(id,body)=>api.post(`/doctor/appointments/${id}/prescriptions`,body).then(r=>r.data).catch(wrap), updatePrescription:(id,body)=>api.put(`/doctor/prescriptions/${id}`,body).then(r=>r.data).catch(wrap),
  listPrescriptions:(params={})=>api.get("/doctor/prescriptions",{params}).then(r=>r.data).catch(wrap), getPrescription:(id)=>api.get(`/doctor/prescriptions/${id}`).then(r=>r.data).catch(wrap), listPatients:(params={})=>api.get("/doctor/patients",{params}).then(r=>r.data).catch(wrap), getPatientOptions:()=>api.get("/doctor/patients/options").then(r=>r.data).catch(wrap), getPatient:(id)=>api.get(`/doctor/patients/${id}`).then(r=>r.data).catch(wrap), getPatientProfile:(id)=>api.get(`/doctor/patients/${id}`).then(r=>r.data).catch(wrap),
  getSummaryBase:(id,appointment_id)=>api.get(`/doctor/patients/${id}/summary-base`,{params:{appointment_id}}).then(r=>r.data).catch(wrap), getDiagnoses:(id)=>api.get(`/doctor/patients/${id}/diagnoses`).then(r=>r.data).catch(wrap), addDiagnosis:(id,body)=>api.post(`/doctor/patients/${id}/diagnoses`,body).then(r=>r.data).catch(wrap), updateDiagnosis:(id,did,body)=>api.patch(`/doctor/patients/${id}/diagnoses/${did}`,body).then(r=>r.data).catch(wrap), deleteDiagnosis:(id,did)=>api.delete(`/doctor/patients/${id}/diagnoses/${did}`).then(()=>null).catch(wrap), createHistorySummary:(id,format,signal)=>api.post(`/doctor/patients/${id}/history-summary`,{format},{timeout:310000,signal}).then(r=>r.data).catch(wrap), getHistoryLinks:(id,complaint,signal)=>api.post(`/doctor/patients/${id}/history-links`,{complaint},{timeout:310000,signal}).then(r=>r.data).catch(wrap), createSummary:(id,appointment_id,signal)=>api.post(`/doctor/patients/${id}/summary`,null,{params:{appointment_id},timeout:310000,signal}).then(r=>r.data).catch(wrap),
  getAllergies:(id)=>api.get(`/doctor/patients/${id}/allergies`).then(r=>r.data).catch(wrap), addAllergy:(id,body)=>api.post(`/doctor/patients/${id}/allergies`,body).then(r=>r.data).catch(wrap), updateAllergy:(id,allergyId,body)=>api.patch(`/doctor/patients/${id}/allergies/${allergyId}`,body).then(r=>r.data).catch(wrap),
  deleteAllergy:(id,allergyId,reason)=>api.delete(`/doctor/patients/${id}/allergies/${allergyId}`,{data:{reason}}).then(r=>r.data).catch(wrap), setAllergyStatus:(id,no_known_allergies)=>api.put(`/doctor/patients/${id}/allergy-status`,{no_known_allergies}).then(r=>r.data).catch(wrap),
  getAllergyHistory:(id)=>api.get(`/doctor/patients/${id}/allergies/history`).then(r=>r.data).catch(wrap), getReportCards:(id)=>api.get(`/doctor/patients/${id}/report-cards`).then(r=>r.data).catch(wrap),
  getSchedule:()=>api.get("/doctor/schedule").then(r=>r.data).catch(wrap), putSchedule:(days)=>api.put("/doctor/schedule",{days}).then(r=>r.data).catch(wrap), saveSchedule:(days)=>api.put("/doctor/schedule",{days}).then(r=>r.data).catch(wrap), getLabTests:()=>api.get("/doctor/lab-tests").then(r=>r.data).catch(wrap), listLabReports:(params={})=>api.get("/doctor/lab-reports",{params}).then(r=>r.data).catch(wrap), createLabReport:(body)=>api.post("/doctor/lab-reports",body).then(r=>r.data).catch(wrap), getLabReport:(id)=>api.get(`/doctor/lab-reports/${id}`).then(r=>r.data).catch(wrap), getLabFile:(id,file_id)=>api.get(`/doctor/lab-reports/${id}/files/${file_id}`,{responseType:"blob"}).then(r=>r.data).catch(wrap),
  getScheduleMonth:(month)=>api.get("/doctor/schedule/month",{params:{month}}).then(r=>r.data).catch(wrap), getScheduleDay:(date)=>api.get("/doctor/schedule/day",{params:{date}}).then(r=>r.data).catch(wrap),
  putException:(date,body)=>api.put(`/doctor/schedule/exceptions/${date}`,body).then(r=>r.data).catch(wrap), deleteException:(date)=>api.delete(`/doctor/schedule/exceptions/${date}`).then(r=>r.data).catch(wrap), leaveRange:(body)=>api.post("/doctor/schedule/exceptions/leave-range",body).then(r=>r.data).catch(wrap),
  cancelAppointment:(id,reason)=>api.post(`/doctor/appointments/${id}/cancel`,{reason}).then(r=>r.data).catch(wrap), proposeReschedule:(id,body)=>api.post(`/doctor/appointments/${id}/reschedule-proposals`,body).then(r=>r.data).catch(wrap),
  listNotifications:()=>api.get("/doctor/notifications").then(r=>r.data).catch(wrap), readNotification:(id)=>api.post(`/doctor/notifications/${id}/read`).then(r=>r.data).catch(wrap), readAllNotifications:()=>api.post("/doctor/notifications/read-all").then(r=>r.data).catch(wrap),
  recommendFollowup:(id,body)=>api.post(`/doctor/appointments/${id}/followup-recommendations`,body).then(r=>r.data).catch(wrap), scheduleFollowup:(id,body)=>api.post(`/doctor/appointments/${id}/followups`,body).then(r=>r.data).catch(wrap),
  listFollowupRecommendations:(params={})=>api.get("/doctor/followup-recommendations",{params}).then(r=>r.data).catch(wrap), withdrawFollowup:(id)=>api.post(`/doctor/followup-recommendations/${id}/withdraw`).then(r=>r.data).catch(wrap),
};
const mock = import.meta.env.VITE_DOCTOR_API_MODE !== "live";
let mockApiPromise;
let mockUserId;
async function getMockApi(){
  const user=loadSession()?.user;
  if(!mockApiPromise || String(user?.id)!==String(mockUserId)){
    mockUserId=user?.id;
    mockApiPromise=import("../data/mockDoctorPortal.js").then(m=>m.createMockApi(user));
  }
  return mockApiPromise;
}
const methods=["getProfile","getHospitalInfo","getDashboard","getSchedule","putSchedule","saveSchedule","getQueue","getAppointment","getSummaryBase","createSummary","getHistoryLinks","getDiagnoses","addDiagnosis","updateDiagnosis","deleteDiagnosis","createHistorySummary","checkIn","setVisitStatus","listPrescriptions","getPrescription","createPrescription","updatePrescription","getLabTests","listLabReports","createLabReport","getLabReport","getLabFile","listPatients","getPatientOptions","getPatient","getPatientProfile","getAllergies","addAllergy","updateAllergy","deleteAllergy","setAllergyStatus","getAllergyHistory","getReportCards"];
const liveOnly=["getScheduleMonth","getScheduleDay","putException","deleteException","leaveRange","cancelAppointment","proposeReschedule","listNotifications","readNotification","readAllNotifications","recommendFollowup","scheduleFollowup","listFollowupRecommendations","withdrawFollowup"];
export const doctorPortalService=mock
  ? { ...Object.fromEntries(methods.map(name=>[name,(...args)=>getMockApi().then(service=>service[name](...args))])), ...Object.fromEntries(liveOnly.map(name=>[name,()=>Promise.reject(Object.assign(new Error("MOCK_UNSUPPORTED"),{code:"MOCK_UNSUPPORTED"}))])) }
  : { ...Object.fromEntries(methods.map(name=>[name,live[name]])), ...Object.fromEntries(liveOnly.map(name=>[name,live[name]])) };
export function errorText(t,err){
  if(!err?.response && !err?.status) return t("auth.errors.network");
  const code=err?.code;
  if(code){const translated=t(`doctor.errors.${code}`);if(translated!==`doctor.errors.${code}`)return translated;}
  return t("auth.errors.generic");
}
