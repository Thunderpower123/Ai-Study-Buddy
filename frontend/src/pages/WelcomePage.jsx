// frontend/src/pages/WelcomePage.jsx
import { useNavigate } from "react-router-dom";
import { useAuth } from "../utils/AuthContext";
import "../styles/WelcomePage.css";

function getGreeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

export default function WelcomePage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const firstName = user?.name?.split(" ")[0] || "there";
  const isReturning = user?.isProfileComplete;

  const handleStart = () => {
    navigate(isReturning ? "/dashboard" : "/student-details", { replace: true });
  };

  return (
    <div className="wlc-root">
      <div className="wlc-card">
        <p className="wlc-greeting">{getGreeting()},</p>
        <h1 className="wlc-name">{firstName} 👋</h1>
        <p className="wlc-sub">{isReturning ? "Good to have you back." : "Ready to start studying?"}</p>
        <button className="wlc-btn" onClick={handleStart}>
          {isReturning ? "Go to Dashboard →" : "+ New Session"}
        </button>
      </div>
    </div>
  );
}
