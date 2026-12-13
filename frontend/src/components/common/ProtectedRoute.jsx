import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../utils/AuthContext';

export default function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <p style={{ textAlign: 'center', marginTop: '2rem' }}>Checking authentication…</p>;
  if (!user)   return <Navigate to="/auth" replace />;

  // New users who haven't completed onboarding must go to /student-details first
  if (!user.isProfileComplete && location.pathname !== '/student-details') {
    return <Navigate to="/student-details" replace />;
  }

  return children;
}
