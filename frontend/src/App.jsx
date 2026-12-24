import { Routes, Route, Navigate } from "react-router-dom";

import Auth from "./pages/Auth";
import { VerifyEmail, ForgotPassword, ResetPassword } from "./pages/AccountEmail";
import Dashboard from "./pages/Dashboard";
import StudentDetails from "./pages/StudentDetails";
import Session from "./pages/SessionPage";
import Profile from "./pages/Profile";

import ProtectedRoute from "./components/common/ProtectedRoute";

function App() {
  return (
    <Routes>
      {/* default */}
      <Route path="/" element={<Navigate to="/auth" replace />} />

      {/* public */}
      <Route path="/auth" element={<Auth />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />

      {/* protected */}
      <Route
        path="/student-details"
        element={
          <ProtectedRoute>
            <StudentDetails />
          </ProtectedRoute>
        }
      />

      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <Dashboard />
          </ProtectedRoute>
        }
      />

      <Route
        path="/session/:id"
        element={
          <ProtectedRoute>
            <Session />
          </ProtectedRoute>
        }
      />

      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <Profile />
          </ProtectedRoute>
        }
      />

      {/* fallback */}
      <Route path="*" element={<Navigate to="/auth" replace />} />
    </Routes>
  );
}

export default App;
