import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { motion, AnimatePresence } from 'framer-motion';
import { useGoogleLogin } from '@react-oauth/google';
import {
  Layers,
  User,
  Mail,
  Phone,
  Lock,
  Eye,
  EyeOff,
  Shield,
  Briefcase,
  Users2,
  ArrowRight,
  AlertCircle,
  Sparkles,
  CheckCircle2,
  Building
} from 'lucide-react';
import { authAPI, tokenManager } from '../../lib/api';
import { COUNTRY_CODES } from './LoginPage';
import { HAS_GOOGLE_CLIENT_ID } from '../../main';

const registerSchema = z.object({
  name: z.string().min(2, 'Full name must be at least 2 characters'),
  email: z.string().email('Please enter a valid email address'),
  countryCode: z.string().default('+91'),
  phone: z.string().min(7, 'Please enter a valid phone number'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
  role: z.enum([
    'ADMIN',
    'PRODUCT_ENGINEER',
    'TEAM_LEAD',
    'ENGINEER',
    'QC_REVIEWER',
    'CLIENT',
    'USER',
  ]),
});

type RegisterFormData = z.infer<typeof registerSchema>;

export default function RegisterPage() {
  const navigate = useNavigate();
  const [showPassword, setShowPassword] = useState(false);
  const [countryCode, setCountryCode] = useState('+91');
  const [serverError, setServerError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Google SSO Modal
  const [showGooglePicker, setShowGooglePicker] = useState(false);
  const [customGoogleEmail, setCustomGoogleEmail] = useState('');
  const [googleLoading, setGoogleLoading] = useState(false);

  const {
    register,
    handleSubmit,
    setValue,
    watch,
    formState: { errors },
  } = useForm<RegisterFormData>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      role: 'ADMIN',
      countryCode: '+91',
    },
  });

  const selectedRole = watch('role');

  const onSubmit = async (data: RegisterFormData) => {
    setServerError(null);
    setIsSubmitting(true);
    try {
      const cleanEmail = data.email.trim().toLowerCase();
      const fullPhoneNumber = `${countryCode}${data.phone.trim().replace(/[^0-9]/g, '')}`;

      const res = await authAPI.register({
        name: data.name.trim(),
        email: cleanEmail,
        phone: fullPhoneNumber,
        password: data.password,
        role: data.role,
      });

      sessionStorage.setItem('qc_pending_otp_email', cleanEmail);

      // Navigate to OTP verification page
      navigate('/auth/verify-otp', {
        state: {
          email: cleanEmail,
          phone: fullPhoneNumber,
          demo_code: res.demo_verification_code,
        },
      });
    } catch (err: any) {
      setServerError(err.message || 'Registration failed. Check connection.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleGoogleAuth = async (
    selectedEmail: string,
    name?: string,
    picture?: string
  ) => {
    setGoogleLoading(true);
    setServerError(null);
    try {
      const data = await authAPI.google({
        credential: selectedEmail,
        email: selectedEmail,
        name: name,
        picture: picture,
        role: selectedRole,
      });

      const resolvedRole = (data.user?.role || selectedRole || 'USER').toUpperCase();
      tokenManager.set(data.access_token);
      if ((data as any).refresh_token) tokenManager.setRefresh((data as any).refresh_token);
      tokenManager.setUserRole(resolvedRole);
      tokenManager.setUserName(data.user?.name || name || selectedEmail.split('@')[0]);

      setShowGooglePicker(false);
      navigate(resolvedRole === 'CLIENT' ? '/dashboard/client' : '/dashboard/admin');
    } catch (err: any) {
      setServerError(err.message || 'Google authorization error');
    } finally {
      setGoogleLoading(false);
    }
  };

  const loginWithGoogle = useGoogleLogin({
    onSuccess: async (tokenResponse) => {
      setGoogleLoading(true);
      setServerError(null);
      try {
        const userInfoRes = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', {
          headers: { Authorization: `Bearer ${tokenResponse.access_token}` },
        });
        const googleUser = await userInfoRes.json();
        await handleGoogleAuth(googleUser.email, googleUser.name, googleUser.picture);
      } catch (err: any) {
        console.error('Google profile fetch error:', err);
        setServerError('Failed to fetch verified Google profile.');
      } finally {
        setGoogleLoading(false);
      }
    },
    onError: (err) => {
      console.warn('Google Popup closed or blocked, opening account selector:', err);
      setShowGooglePicker(true);
    },
  });

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col md:flex-row text-white selection:bg-indigo-500 selection:text-white">
      {/* ─── LEFT COLUMN: Brand & Workflow Illustration ─── */}
      <div className="hidden lg:flex lg:w-5/12 bg-gradient-to-br from-slate-900 via-indigo-950/70 to-slate-950 p-12 flex-col justify-between relative border-r border-slate-800/80 overflow-hidden">
        <div className="absolute -top-32 -left-32 w-96 h-96 bg-indigo-600/20 blur-[130px] rounded-full pointer-events-none" />
        <div className="absolute -bottom-32 -right-32 w-96 h-96 bg-violet-600/20 blur-[130px] rounded-full pointer-events-none" />

        <Link to="/" className="inline-flex items-center gap-3 z-10 group">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-500 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/30">
            <Layers className="w-5 h-5 text-white" />
          </div>
          <div>
            <span className="font-extrabold text-lg tracking-tight text-white block">QUADE CONNECT</span>
            <span className="text-[10px] tracking-widest text-slate-400 uppercase font-semibold block -mt-0.5">Enterprise Work OS</span>
          </div>
        </Link>

        <div className="my-auto z-10 max-w-sm">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-xs font-semibold mb-6">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Phase 1 Verified Foundation</span>
          </div>
          <h2 className="text-3xl xl:text-4xl font-black text-white leading-tight">
            Start building your sovereign team boards.
          </h2>
          <p className="mt-4 text-xs text-slate-400 leading-relaxed">
            Every account gets an isolated workspace with real-time Monday.com boards, dynamic column EAV storage, and instant cell editing.
          </p>

          <div className="mt-6 space-y-3">
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Real-time email OTP dispatch</span>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Global Country Code dialing (+91, +1, +44, +971)</span>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Dual Google OAuth 2.0 &amp; Credential storage</span>
            </div>
          </div>
        </div>

        <div className="text-xs text-slate-500 flex items-center justify-between z-10 pt-6 border-t border-slate-800/60">
          <span>&copy; 2026 QUADE CONNECT</span>
          <span className="text-emerald-400 font-medium">&bull; 100% Data Sovereignty</span>
        </div>
      </div>

      {/* ─── RIGHT COLUMN: Registration Form ─── */}
      <div className="w-full lg:w-7/12 flex flex-col justify-center items-center px-6 py-12 relative overflow-y-auto">
        <div className="w-full max-w-lg">
          <div className="mb-6">
            <div className="flex items-center justify-between">
              <h1 className="text-2xl font-black text-white">Create an account</h1>
              <span className="text-[11px] px-2.5 py-1 rounded bg-indigo-500/20 text-indigo-300 font-mono font-bold">
                STEP 1 OF 2
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Account data is staged securely and committed to PostgreSQL upon OTP verification.
            </p>
          </div>

          {serverError && (
            <div className="mb-5 p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-start gap-2.5">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{serverError}</span>
            </div>
          )}

          {/* Google SSO Button */}
          <button
            type="button"
            onClick={() => (HAS_GOOGLE_CLIENT_ID ? loginWithGoogle() : setShowGooglePicker(true))}
            disabled={googleLoading}
            className="w-full py-3 px-4 rounded-xl border border-slate-700 bg-slate-900/90 hover:bg-slate-800 text-slate-200 font-semibold text-sm flex items-center justify-center gap-3 transition-all hover:border-slate-600 mb-2 shadow-sm"
          >
            <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
            </svg>
            <span>{googleLoading ? 'Connecting to Google...' : 'Continue with Google'}</span>
          </button>

          <div className="flex items-center justify-between mb-4 text-[10px] text-slate-500">
            <span>Google Project: quade-connect</span>
            <button
              type="button"
              onClick={() => setShowGooglePicker(true)}
              className="text-indigo-400 hover:underline"
            >
              Account Selector (Frame 2)
            </button>
          </div>

          <div className="flex items-center gap-3 my-5">
            <div className="h-px bg-slate-800 flex-1" />
            <span className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">Or enter account details</span>
            <div className="h-px bg-slate-800 flex-1" />
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {/* Full Name */}
            <div>
              <label className="form-label text-xs">Full Name</label>
              <div className="relative">
                <input
                  type="text"
                  placeholder="Karnesh Vance"
                  {...register('name')}
                  className="form-input text-sm pl-10"
                />
                <User className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              </div>
              {errors.name && <p className="form-error">{errors.name.message}</p>}
            </div>

            {/* Email */}
            <div>
              <label className="form-label text-xs">Work Email Address</label>
              <div className="relative">
                <input
                  type="email"
                  placeholder="karnesh@company.com"
                  {...register('email')}
                  className="form-input text-sm pl-10"
                />
                <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              </div>
              {errors.email && <p className="form-error">{errors.email.message}</p>}
            </div>

            {/* Phone with Country Code Selector (+91 India Default) */}
            <div>
              <label className="form-label text-xs">Mobile Phone Number (Select Country)</label>
              <div className="flex gap-2">
                <div className="relative w-36 shrink-0">
                  <select
                    value={countryCode}
                    onChange={(e) => {
                      setCountryCode(e.target.value);
                      setValue('countryCode', e.target.value);
                    }}
                    className="form-input text-xs py-3 pr-6 bg-slate-900 border-slate-700 text-white font-mono cursor-pointer"
                  >
                    {COUNTRY_CODES.map((c) => (
                      <option key={c.code} value={c.code} className="bg-slate-900 text-white">
                        {c.flag} {c.code} ({c.country.split(' ')[0]})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="relative flex-1">
                  <input
                    type="tel"
                    placeholder="98765 43210"
                    {...register('phone')}
                    className="form-input text-sm pl-10"
                  />
                  <Phone className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                </div>
              </div>
              {errors.phone && <p className="form-error">{errors.phone.message}</p>}
            </div>

            {/* Password */}
            <div>
              <label className="form-label text-xs">Password</label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Minimum 6 characters"
                  {...register('password')}
                  className="form-input text-sm pl-10 pr-10"
                />
                <Lock className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {errors.password && <p className="form-error">{errors.password.message}</p>}
            </div>

            {/* Role Selection (Spec 1.2 Role Permission Matrix) */}
            <div>
              <label className="form-label text-xs">Choose Role / Access Level (1.2 Permission Matrix)</label>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {[
                  { key: 'ADMIN', label: 'ADMIN', sub: 'Full Governance & Approver', icon: <Shield className="w-3.5 h-3.5 text-indigo-400" /> },
                  { key: 'PRODUCT_ENGINEER', label: 'PRODUCT ENG', sub: 'Approver · Assign & Build', icon: <Shield className="w-3.5 h-3.5 text-cyan-400" /> },
                  { key: 'TEAM_LEAD', label: 'TEAM LEAD', sub: 'Approver · Team & Work Orders', icon: <Users2 className="w-3.5 h-3.5 text-emerald-400" /> },
                  { key: 'ENGINEER', label: 'COMMON ENG', sub: 'Assigned Projects & Tasks', icon: <Users2 className="w-3.5 h-3.5 text-violet-400" /> },
                  { key: 'QC_REVIEWER', label: 'QC REVIEWER', sub: 'Assigned QC & Reviews', icon: <CheckCircle2 className="w-3.5 h-3.5 text-purple-400" /> },
                  { key: 'CLIENT', label: 'CLIENT', sub: 'Submit & Track Own Projects', icon: <Briefcase className="w-3.5 h-3.5 text-amber-400" /> },
                ].map((r) => (
                  <div
                    key={r.key}
                    onClick={() => setValue('role', r.key as RegisterFormData['role'])}
                    className={`p-2.5 rounded-xl border cursor-pointer transition-all ${
                      selectedRole === r.key
                        ? 'border-indigo-500 bg-indigo-500/20 ring-1 ring-indigo-500'
                        : 'border-slate-800 bg-slate-900/60 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center gap-1.5 font-bold text-[11px] text-white mb-0.5">
                      {r.icon}
                      <span>{r.label}</span>
                    </div>
                    <span className="text-[10px] text-slate-400 block leading-tight">{r.sub}</span>
                  </div>
                ))}
              </div>
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full btn-primary text-sm flex items-center justify-center gap-2 mt-6 py-3.5 shadow-indigo-500/30"
            >
              {isSubmitting ? (
                <span className="inline-flex items-center gap-2">
                  <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  Dispatching OTP...
                </span>
              ) : (
                <>
                  <span>Send 6-Digit OTP Verification</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-6 text-center text-xs text-slate-400">
            Already have an account?{' '}
            <Link to="/auth/login" className="text-indigo-400 font-semibold hover:underline">
              Sign in to workspace
            </Link>
          </div>
        </div>
      </div>

      {/* ─── GOOGLE SSO ACCOUNT PICKER (Matching Figma Frame 2) ─── */}
      <AnimatePresence>
        {showGooglePicker && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
            <motion.div
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-md bg-white text-slate-900 rounded-2xl shadow-2xl p-6 overflow-hidden relative"
            >
              <div className="flex items-center gap-2 mb-2">
                <svg className="w-5 h-5 shrink-0" viewBox="0 0 24 24">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                </svg>
                <span className="font-semibold text-sm text-slate-700">Sign in with Google</span>
              </div>

              <h3 className="text-xl font-bold text-slate-900 mt-3">Choose an account</h3>
              <p className="text-xs text-slate-500 mb-6">to continue to QUADE CONNECT</p>

              <div className="space-y-2 border-t border-b border-slate-100 py-3 mb-4">
                <button
                  type="button"
                  onClick={() => handleGoogleAuth('karnesh1050@gmail.com')}
                  disabled={googleLoading}
                  className="w-full p-3 rounded-xl hover:bg-slate-50 transition-colors flex items-center gap-3 text-left border border-transparent hover:border-slate-200"
                >
                  <div className="w-10 h-10 rounded-full bg-indigo-600 text-white font-bold flex items-center justify-center text-sm shrink-0">
                    K
                  </div>
                  <div className="overflow-hidden">
                    <span className="font-semibold text-sm text-slate-900 block truncate">Karnesh</span>
                    <span className="text-xs text-slate-500 block truncate">karnesh1050@gmail.com</span>
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => handleGoogleAuth('karne_d4nn9uo@enterprise.com')}
                  disabled={googleLoading}
                  className="w-full p-3 rounded-xl hover:bg-slate-50 transition-colors flex items-center gap-3 text-left border border-transparent hover:border-slate-200"
                >
                  <div className="w-10 h-10 rounded-full bg-violet-600 text-white font-bold flex items-center justify-center text-sm shrink-0">
                    Q
                  </div>
                  <div className="overflow-hidden">
                    <span className="font-semibold text-sm text-slate-900 block truncate">Quade Workspace Admin</span>
                    <span className="text-xs text-slate-500 block truncate">karne_d4nn9uo@enterprise.com</span>
                  </div>
                </button>
              </div>

              <div className="mt-3">
                <label className="text-[11px] font-bold text-slate-600 block mb-1.5 uppercase tracking-wider">
                  Or enter any Google account:
                </label>
                <div className="flex gap-2">
                  <input
                    type="email"
                    value={customGoogleEmail}
                    onChange={(e) => setCustomGoogleEmail(e.target.value)}
                    placeholder="user@gmail.com"
                    className="flex-1 px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:border-indigo-600"
                  />
                  <button
                    type="button"
                    onClick={() => handleGoogleAuth(customGoogleEmail)}
                    disabled={!customGoogleEmail.includes('@') || googleLoading}
                    className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-bold"
                  >
                    Authenticate
                  </button>
                </div>
              </div>

              <div className="mt-6 flex items-center justify-between pt-4 border-t border-slate-100 text-xs">
                <span className="text-slate-400">Stores session in PostgreSQL</span>
                <button
                  type="button"
                  onClick={() => setShowGooglePicker(false)}
                  className="text-slate-500 hover:text-slate-800 font-semibold"
                >
                  Cancel
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  );
}
