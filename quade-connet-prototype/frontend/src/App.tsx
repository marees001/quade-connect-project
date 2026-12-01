import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/auth/LoginPage';
import RegisterPage from './pages/auth/RegisterPage';
import OTPVerificationPage from './pages/auth/OTPVerificationPage';
import AdminDashboard from './pages/dashboard/AdminDashboard';
import AnalyticsDashboard from './pages/dashboard/AnalyticsDashboard';
import ClientDashboard from './pages/dashboard/ClientDashboard';
import PEDashboard from './pages/dashboard/PEDashboard';
import EngineerDashboard from './pages/dashboard/EngineerDashboard';
import QCDashboard from './pages/dashboard/QCDashboard';
import ProjectWorkspace from './pages/dashboard/ProjectWorkspace';
import WorkOrderDetailPage from './pages/dashboard/WorkOrderDetailPage';
import EngineerWorkOrderDetail from './pages/dashboard/EngineerWorkOrderDetail';
import EmployeeDashboard from './pages/dashboard/EmployeeDashboard';
import QuadeAiPetChatbot from './components/QuadeAiPetChatbot';
import { tokenManager } from './lib/api';

export function resolveHomeRouteForRole(rawRole?: string | null): string {
  const role = (rawRole || '').trim().toLowerCase();
  if (role === 'client') return '/dashboard/client';
  if (role === 'engineer') return '/dashboard/engineer';
  if (role === 'qc' || role === 'qc_reviewer') return '/dashboard/qc';
  if (role === 'product_engineer' || role === 'team_lead' || role === 'pm' || role === 'project_manager') {
    return '/dashboard/product-engineer';
  }
  return '/dashboard/admin';
}

function ProtectedRoute({
  children,
  allowedRoles,
}: {
  children: React.ReactNode;
  allowedRoles?: string[];
}) {
  const token = tokenManager.get();
  if (!token) {
    return <Navigate to="/auth/login" replace />;
  }
  if (allowedRoles && allowedRoles.length > 0) {
    const role = (tokenManager.getUserRole() || '').toLowerCase();
    if (role && !allowedRoles.includes(role)) {
      return <Navigate to={resolveHomeRouteForRole(role)} replace />;
    }
  }
  return <>{children}</>;
}

function DashboardRedirect() {
  const role = tokenManager.getUserRole();
  return <Navigate to={resolveHomeRouteForRole(role)} replace />;
}

export default function App() {
  return (
    <>
      <Routes>
      {/* Public Landing & Marketing */}
      <Route path="/" element={<LandingPage />} />

      {/* Production Auth Flow */}
      <Route path="/auth/login" element={<LoginPage />} />
      <Route path="/auth/register" element={<RegisterPage />} />
      <Route path="/auth/verify-otp" element={<OTPVerificationPage />} />

      {/* Admin Dashboard (strictly guarded; Engineers redirect to /dashboard/engineer) */}
      <Route
        path="/dashboard/admin"
        element={
          <ProtectedRoute
            allowedRoles={[
              'admin',
              'operations_head',
              'finance',
              'product_engineer',
              'team_lead',
              'pm',
              'project_manager',
            ]}
          >
            <AdminDashboard />
          </ProtectedRoute>
        }
      />

      {/* Phase 7: Executive Analytics Hub (strictly Admin & Product Engineer only) */}
      <Route
        path="/dashboard/admin/analytics"
        element={
          <ProtectedRoute allowedRoles={['admin', 'product_engineer']}>
            <AnalyticsDashboard />
          </ProtectedRoute>
        }
      />

      {/* Product Engineer Command Center */}
      <Route
        path="/dashboard/product-engineer"
        element={
          <ProtectedRoute
            allowedRoles={[
              'admin',
              'product_engineer',
              'team_lead',
              'pm',
              'project_manager',
            ]}
          >
            <PEDashboard />
          </ProtectedRoute>
        }
      />

      {/* Engineer Dashboard */}
      <Route
        path="/dashboard/engineer"
        element={
          <ProtectedRoute
            allowedRoles={[
              'engineer',
              'admin',
              'product_engineer',
              'team_lead',
              'pm',
              'project_manager',
            ]}
          >
            <EngineerDashboard />
          </ProtectedRoute>
        }
      />

      {/* QC Dashboard */}
      <Route
        path="/dashboard/qc"
        element={
          <ProtectedRoute
            allowedRoles={[
              'qc',
              'qc_reviewer',
              'admin',
              'product_engineer',
              'team_lead',
              'pm',
              'project_manager',
            ]}
          >
            <QCDashboard />
          </ProtectedRoute>
        }
      />

      {/* Client Dashboard: 1:1 Figma Clients Portal */}
      <Route
        path="/dashboard/client"
        element={
          <ProtectedRoute>
            <ClientDashboard />
          </ProtectedRoute>
        }
      />

      {/* Unified 5-Tab Project Workspace for ALL Authenticated Roles */}
      <Route
        path="/projects/:projectId/workspace"
        element={
          <ProtectedRoute>
            <ProjectWorkspace />
          </ProtectedRoute>
        }
      />

      {/* Full-Page Work Order Detail Workspace (Engineers get the strict 6-tab EngineerWorkOrderDetail) */}
      <Route
        path="/projects/:projectId/work-orders/:workOrderId"
        element={
          <ProtectedRoute>
            {(tokenManager.getUserRole() || '').toLowerCase() === 'engineer' ? (
              <EngineerWorkOrderDetail />
            ) : (
              <WorkOrderDetailPage />
            )}
          </ProtectedRoute>
        }
      />

      {/* Direct Phase 5 6-Tab Engineer Work Order Workspace Route */}
      <Route
        path="/engineer/work-orders/:workOrderId"
        element={
          <ProtectedRoute
            allowedRoles={[
              'engineer',
              'admin',
              'product_engineer',
              'team_lead',
              'pm',
              'project_manager',
            ]}
          >
            <EngineerWorkOrderDetail />
          </ProtectedRoute>
        }
      />

      {/* Employee Experience Module: My Workspace (Dashboard, My Day, My Questions) */}
      <Route
        path="/dashboard/employee"
        element={
          <ProtectedRoute>
            <EmployeeDashboard />
          </ProtectedRoute>
        }
      />

      {/* Dashboard Root Redirection */}
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <DashboardRedirect />
          </ProtectedRoute>
        }
      />

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/auth/login" replace />} />
      </Routes>
      <QuadeAiPetChatbot />
    </>
  );
}
