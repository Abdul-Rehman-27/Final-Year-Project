import { Navigate, Route, Routes } from "react-router-dom";

import DashboardLayout from "../components/layout/DashboardLayout.jsx";
import { ADMIN_NAV } from "../config/adminNav.js";
import AdminDepartments from "../pages/admin/AdminDepartments.jsx";
import AdminHospitalProfile from "../pages/admin/AdminHospitalProfile.jsx";
import AdminEvaluation from "../pages/admin/AdminEvaluation.jsx";
import AdminKnowledgeBase from "../pages/admin/AdminKnowledgeBase.jsx";
import AdminOverview from "../pages/admin/AdminOverview.jsx";
import AdminPermissions from "../pages/admin/AdminPermissions.jsx";
import AdminRoles from "../pages/admin/AdminRoles.jsx";
import AdminStaff from "../pages/admin/AdminStaff.jsx";
import AdminAuditLogs from "../pages/admin/AdminAuditLogs.jsx";
import AuthPage from "../pages/auth/AuthPage.jsx";
import PatientChat from "../pages/dashboards/PatientChat.jsx";
import PatientLayout from "../components/patient/PatientLayout.jsx";
import PatientDashboard from "../pages/patient/PatientDashboard.jsx";
import PatientAppointments from "../pages/patient/PatientAppointments.jsx";
import PatientPrescriptions from "../pages/patient/PatientPrescriptions.jsx";
import PatientLabReports from "../pages/patient/PatientLabReports.jsx";
import PatientReschedule from "../pages/patient/PatientReschedule.jsx";
import TokenPage from "../pages/patient/print/TokenPage.jsx";
import PrescriptionPage from "../pages/patient/print/PrescriptionPage.jsx";
import RadiologyReportPage from "../pages/patient/print/RadiologyReportPage.jsx";
import LabReportPage from "../pages/patient/print/LabReportPage.jsx";
import NotFound from "../pages/NotFound.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";
import DoctorShell from "../components/doctor/DoctorShell.jsx";
import DoctorDashboard from "../pages/doctor/DoctorDashboard.jsx";
import DoctorAvailability from "../pages/doctor/DoctorAvailability.jsx";
import DoctorCalendar from "../pages/doctor/DoctorCalendar.jsx";
import DoctorQueue from "../pages/doctor/DoctorQueue.jsx";
import DoctorAppointment from "../pages/doctor/DoctorAppointment.jsx";
import DoctorSummary from "../pages/doctor/DoctorSummary.jsx";
import DoctorWritePrescription from "../pages/doctor/DoctorWritePrescription.jsx";
import DoctorPrescriptions from "../pages/doctor/DoctorPrescriptions.jsx";
import DoctorPatients from "../pages/doctor/DoctorPatients.jsx";
import DoctorPatientProfile from "../pages/doctor/DoctorPatientProfile.jsx";
import DoctorLabTests from "../pages/doctor/DoctorLabTests.jsx";
import DoctorPrintDev from "../pages/doctor/DoctorPrintDev.jsx";
import ReceptionShell from "../components/reception/ReceptionShell.jsx";
import ReceptionDashboard from "../pages/reception/ReceptionDashboard.jsx";
import ReceptionScan from "../pages/reception/ReceptionScan.jsx";
import ReceptionStub from "../pages/reception/ReceptionStub.jsx";
import PhoneScan from "../pages/reception/PhoneScan.jsx";
import ReceptionTokenPage from "../pages/reception/print/ReceptionTokenPage.jsx";

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />

      <Route
        path="/patient"
        element={<ProtectedRoute role="patient"><PatientLayout /></ProtectedRoute>}
      >
        <Route index element={<PatientDashboard />} />
        <Route path="appointments" element={<PatientAppointments />} />
        <Route path="appointments/:id/edit" element={<PatientReschedule />} />
        <Route path="prescriptions" element={<PatientPrescriptions />} />
        <Route path="lab-reports" element={<PatientLabReports />} />
        <Route path="assistant" element={<PatientChat />} />
      </Route>
      <Route path="/patient/print/token" element={<ProtectedRoute role="patient"><TokenPage /></ProtectedRoute>} />
      <Route path="/patient/print/prescription" element={<ProtectedRoute role="patient"><PrescriptionPage /></ProtectedRoute>} />
      <Route path="/patient/print/radiology-report" element={<ProtectedRoute role="patient"><RadiologyReportPage /></ProtectedRoute>} />
      <Route path="/patient/print/lab-report" element={<ProtectedRoute role="patient"><LabReportPage /></ProtectedRoute>} />
      <Route path="/doctor" element={<ProtectedRoute role="doctor"><DoctorShell /></ProtectedRoute>}>
        <Route index element={<DoctorDashboard />} />
        <Route path="availability" element={<DoctorAvailability />} />
        <Route path="calendar" element={<DoctorCalendar />} />
        <Route path="queue" element={<DoctorQueue />} />
        <Route path="queue/:appointmentId" element={<DoctorAppointment />} />
        <Route path="queue/:appointmentId/summary" element={<DoctorSummary />} />
        <Route path="queue/:appointmentId/prescription/new" element={<DoctorWritePrescription />} />
        <Route path="prescriptions" element={<DoctorPrescriptions />} />
        <Route path="patients" element={<DoctorPatients />} />
        <Route path="patients/:patientId" element={<DoctorPatientProfile />} />
        <Route path="patients/:patientId/summary" element={<DoctorSummary />} />
        <Route path="lab-tests" element={<DoctorLabTests />} />
        {import.meta.env.DEV && <Route path="dev/print" element={<DoctorPrintDev />} />}
      </Route>

      {/* Receptionist portal (role "receptionist"; dashboardPath() sends the role to /receptionist) */}
      <Route path="/receptionist" element={<ProtectedRoute role="receptionist"><ReceptionShell /></ProtectedRoute>}>
        <Route index element={<ReceptionDashboard />} />
        <Route path="scan" element={<ReceptionScan />} />
        <Route path="book" element={<ReceptionStub titleKey="reception.stub.book" />} />
        <Route path="appointments" element={<ReceptionStub titleKey="reception.stub.appointments" />} />
        <Route path="queue" element={<ReceptionStub titleKey="reception.stub.queue" />} />
        <Route path="slots" element={<ReceptionStub titleKey="reception.stub.slots" />} />
      </Route>
      <Route path="/receptionist/print/token" element={<ProtectedRoute role="receptionist"><ReceptionTokenPage /></ProtectedRoute>} />

      {/* Phone scanner page: opened on the receptionist's phone over USB; the pairing secret in the #hash is the credential */}
      <Route path="/phone-scan" element={<PhoneScan />} />

      {/* Admin portal: sidebar layout + nested pages */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute role="admin">
            <DashboardLayout navItems={ADMIN_NAV} />
          </ProtectedRoute>
        }
      >
        <Route index element={<AdminOverview />} />
        <Route path="staff" element={<AdminStaff />} />
        <Route path="departments" element={<AdminDepartments />} />
        <Route path="hospital-profile" element={<AdminHospitalProfile />} />
        <Route path="roles" element={<AdminRoles />} />
        <Route path="permissions" element={<AdminPermissions />} />
        <Route path="evaluation" element={<AdminEvaluation />} />
        <Route path="knowledge-base" element={<AdminKnowledgeBase />} />
        <Route path="audit-logs" element={<AdminAuditLogs />} />
      </Route>

      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
