import { ToastProvider } from './components/Toasts';
import { AuthProvider, useAuth } from './features/auth/AuthContext';
import { LoginPage } from './features/auth/LoginPage';
import { Dashboard } from './pages/Dashboard';

function Gate() {
  const { token } = useAuth();
  return token ? <Dashboard key={token} /> : <LoginPage />;
}

export function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <Gate />
      </ToastProvider>
    </AuthProvider>
  );
}
