import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { motion, AnimatePresence } from 'framer-motion';
import { useGoogleLogin } from '@react-oauth/google';
import {
  Layers,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Phone,
  ArrowRight,
  AlertCircle,
  CheckCircle2,
  Sparkles,
  BarChart2,
  TrendingUp,
  Shield,
  Briefcase,
  Users
} from 'lucide-react';
import { authAPI, tokenManager } from '../../lib/api';
import { resolveHomeRouteForRole } from '../../App';
import { HAS_GOOGLE_CLIENT_ID } from '../../main';

export const COUNTRY_CODES = [
  { code: '+91', country: 'India', flag: '🇮🇳' },
  { code: '+1', country: 'United States', flag: '🇺🇸' },
  { code: '+44', country: 'United Kingdom', flag: '🇬🇧' },
  { code: '+971', country: 'UAE', flag: '🇦🇪' },
  { code: '+65', country: 'Singapore', flag: '🇸🇬' },
  { code: '+61', country: 'Australia', flag: '🇦🇺' },
  { code: '+49', country: 'Germany', flag: '🇩🇪' },
  { code: '+33', country: 'France', flag: '🇫🇷' },
  { code: '+81', country: 'Japan', flag: '🇯🇵' },
];

const loginSchema = z.object({
  inputType: z.enum(['email', 'phone']),
  email: z.string().optional(),
  countryCode: z.string().default('+91'),
  phone: z.string().optional(),
  password: z.string().min(6, 'Password must be at least 6 characters'),
}).superRefine((data, ctx) => {
  if (data.inputType === 'email') {
    if (!data.email || !data.email.trim().includes('@')) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Please enter a valid email address',
        path: ['email'],
      });
    }
  } else {
    const digits = (data.phone || '').replace(/[^0-9]/g, '');
    if (digits.length < 7) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Please enter a valid phone number',
        path: ['phone'],
      });
    }
  }
});

type LoginFormData = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const isClientMode = searchParams.get('mode') === 'client';

  const [activeTab, setActiveTab] = useState<'USER' | 'CLIENT'>(isClientMode ? 'CLIENT' : 'USER');
  const [loginMethod, setLoginMethod] = useState<'email' | 'phone'>('email');
  const [countryCode, setCountryCode] = useState('+91');
  const [showPassword, setShowPassword] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Google SSO Modal (matching Figma Frame 2 "Choose an account")
  const [showGooglePicker, setShowGooglePicker] = useState(false);
  const [customGoogleEmail, setCustomGoogleEmail] = useState('');
  const [googleLoading, setGoogleLoading] = useState(false);

  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      inputType: 'email',
      countryCode: '+91',
    },
  });

  const onSubmit = async (data: LoginFormData) => {
    setServerError(null);
    setIsSubmitting(true);
    try {
      const identifier =
        loginMethod === 'email'
          ? (data.email || '').trim().toLowerCase()
          : `${countryCode}${(data.phone || '').trim().replace(/[^0-9]/g, '')}`;

      const res = await authAPI.login({
        identifier: identifier,
        password: data.password,
      });

      const role = res.user?.role || res.role || activeTab;
      const name = res.user?.name || res.name || 'User';

      tokenManager.set(res.access_token);
      if ((res as any).refresh_token) tokenManager.setRefresh((res as any).refresh_token);
      tokenManager.setUserRole(role);
      tokenManager.setUserName(name);

      if (activeTab === 'CLIENT' || role === 'CLIENT') {
        navigate('/dashboard/client');
      } else {
        navigate(resolveHomeRouteForRole(role));
      }
    } catch (err: any) {
      setServerError(err.message || 'Authentication failed. Please verify credentials.');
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
      const desiredRole = activeTab === 'CLIENT' ? 'CLIENT' : 'ADMIN';
      const data = await authAPI.google({
        credential: selectedEmail,
        email: selectedEmail,
        name: name,
        picture: picture,
        role: desiredRole,
      });

      const resolvedRole = data.user?.role || desiredRole;
      tokenManager.set(data.access_token);
      if ((data as any).refresh_token) tokenManager.setRefresh((data as any).refresh_token);
      tokenManager.setUserRole(resolvedRole);
      tokenManager.setUserName(data.user?.name || name || selectedEmail.split('@')[0]);

      setShowGooglePicker(false);
      if (activeTab === 'CLIENT' || resolvedRole === 'CLIENT') {
        navigate('/dashboard/client');
      } else {
        navigate(resolveHomeRouteForRole(resolvedRole));
      }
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
    <div className="min-h-screen bg-slate-950 flex flex-col text-white selection:bg-indigo-500 selection:text-white">
      {/* ─── FIGMA 1:1 LIVE PROTOTYPE TOP BAR ─── */}
      <div className="h-9 bg-[#0b0c10] border-b border-[#252530] px-4 flex items-center justify-between z-30 select-none text-[11px]">
        <div className="flex items-center gap-2">
          <span className="px-2 py-0.5 rounded bg-[#302044] text-[#a98ae8] font-bold text-[10px] tracking-wider uppercase border border-[#a98ae8]/30">
            FIGMA 1:1 LIVE PROTOTYPE
          </span>
          <span className="text-[#a5a3b2] font-medium hidden sm:inline">QuadeConnect PM Workspace</span>
        </div>
        <div className="flex items-center gap-1.5 font-medium">
          <span className="px-3 py-1 rounded bg-[#a98ae8] text-[#101116] font-bold shadow-xs">
            01 - Sign In
          </span>
          <Link
            to="/dashboard/admin"
            className="px-3 py-1 rounded bg-[#1e1e28] text-[#a5a3b2] hover:text-white hover:bg-[#252530] transition"
          >
            02 - Overview
          </Link>
          <Link
            to="/dashboard/client"
            className="px-3 py-1 rounded bg-[#1e1e28] text-[#a5a3b2] hover:text-white hover:bg-[#252530] transition"
          >
            03 - Clients
          </Link>
        </div>
      </div>

      <div className="flex-1 flex flex-col md:flex-row">
      {/* ─── LEFT COLUMN: Figma Frame Marketing Graphic ─── */}
      <div className="hidden lg:flex lg:w-1/2 bg-gradient-to-br from-slate-900 via-indigo-950/70 to-slate-950 p-12 flex-col justify-between relative border-r border-slate-800/80 overflow-hidden">
        {/* Glow ambient */}
        <div className="absolute -top-32 -left-32 w-96 h-96 bg-indigo-600/20 blur-[130px] rounded-full pointer-events-none" />
        <div className="absolute -bottom-32 -right-32 w-96 h-96 bg-violet-600/20 blur-[130px] rounded-full pointer-events-none" />

        {/* Brand */}
        <Link to="/" className="inline-flex items-center gap-3 z-10 group">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-500 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/30">
            <Layers className="w-5 h-5 text-white" />
          </div>
          <div>
            <span className="font-extrabold text-lg tracking-tight text-white block">QUADE CONNECT</span>
            <span className="text-[10px] tracking-widest text-slate-400 uppercase font-semibold block -mt-0.5">Sovereign Work Management</span>
          </div>
        </Link>

        {/* Hero Headline from Figma Fig 1 */}
        <div className="my-auto z-10 max-w-lg">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-xs font-semibold mb-6">
            <Sparkles className="w-3.5 h-3.5" />
            <span>{activeTab === 'CLIENT' ? 'Client Access Portal' : 'Enterprise Unified Workspace'}</span>
          </div>
          <h1 className="text-4xl xl:text-5xl font-black text-white leading-tight tracking-tight">
            Big ideas.<br />
            Connected people.<br />
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-indigo-400 via-violet-300 to-purple-400">
              Extraordinary work.
            </span>
          </h1>
          <p className="mt-4 text-sm text-slate-400 leading-relaxed">
            Eliminate per-seat SaaS costs. Real-time Monday.com boards, strict multi-role governance, and complete data sovereignty.
          </p>

          {/* Interactive Card Mockup matching Figma Frame Fig 1 */}
          <div className="mt-8 p-5 rounded-2xl glass-card bg-slate-900/80 border border-slate-700/60 shadow-2xl space-y-4">
            <div className="flex items-center justify-between text-xs text-slate-400 border-b border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <BarChart2 className="w-4 h-4 text-indigo-400" />
                <span className="font-semibold text-white">Project Health &amp; Deliverables</span>
              </div>
              <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-bold text-[10px]">98% ON TRACK</span>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div className="p-3 rounded-xl bg-slate-950/60 border border-slate-800/80">
                <span className="text-[10px] text-slate-400 block">Active Tasks</span>
                <span className="text-lg font-bold text-white">42</span>
              </div>
              <div className="p-3 rounded-xl bg-slate-950/60 border border-slate-800/80">
                <span className="text-[10px] text-slate-400 block">Completed</span>
                <span className="text-lg font-bold text-emerald-400">38</span>
              </div>
              <div className="p-3 rounded-xl bg-slate-950/60 border border-slate-800/80">
                <span className="text-[10px] text-slate-400 block">Team Speed</span>
                <span className="text-lg font-bold text-indigo-400">12ms</span>
              </div>
            </div>
          </div>
        </div>

        {/* Footer info */}
        <div className="text-xs text-slate-500 flex items-center justify-between z-10 pt-6 border-t border-slate-800/60">
          <span>&copy; 2026 QUADE CONNECT</span>
          <span className="text-emerald-400 font-medium flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" /> Local-First Active
          </span>
        </div>
      </div>

      {/* ─── RIGHT COLUMN: Interactive Form matching Figma Fig 1 ─── */}
      <div className="w-full lg:w-1/2 flex flex-col justify-center items-center px-6 py-12 relative overflow-y-auto">
        <div className="w-full max-w-md">
          {/* Mobile brand header */}
          <div className="lg:hidden mb-8 text-center">
            <Link to="/" className="inline-flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center">
                <Layers className="w-5 h-5 text-white" />
              </div>
              <span className="font-black text-xl text-white">QUADE CONNECT</span>
            </Link>
          </div>

          {/* Role Mode Switcher Tabs */}
          <div className="grid grid-cols-2 p-1 rounded-xl bg-slate-900 border border-slate-800 mb-6">
            <button
              type="button"
              onClick={() => {
                setActiveTab('USER');
                setServerError(null);
              }}
              className={`py-2 text-xs font-bold rounded-lg transition-all flex items-center justify-center gap-2 ${
                activeTab === 'USER'
                  ? 'bg-indigo-600 text-white shadow-md'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              <span>Team &amp; Admin</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab('CLIENT');
                setServerError(null);
              }}
              className={`py-2 text-xs font-bold rounded-lg transition-all flex items-center justify-center gap-2 ${
                activeTab === 'CLIENT'
                  ? 'bg-amber-600 text-white shadow-md'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Briefcase className="w-3.5 h-3.5" />
              <span>Client Portal</span>
            </button>
          </div>

          <div className="mb-6">
            <h2 className="text-2xl font-black text-white">
              {activeTab === 'CLIENT' ? 'Client Workspace Login' : 'Welcome back'}
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              {activeTab === 'CLIENT'
                ? 'Sign in to access your assigned client deliverable boards'
                : 'Sign in to your organization sovereign workspace'}
            </p>
          </div>

          {serverError && (
            <div className="mb-5 p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-start gap-2.5">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{serverError}</span>
            </div>
          )}

          {/* Google OAuth Button matching Figma Frame 1 & 2 */}
          <button
            type="button"
            onClick={() => (HAS_GOOGLE_CLIENT_ID ? loginWithGoogle() : setShowGooglePicker(true))}
            disabled={googleLoading}
            className="w-full py-3 px-4 rounded-xl border border-slate-700 bg-slate-900/90 hover:bg-slate-800 text-slate-200 font-semibold text-sm flex items-center justify-center gap-3 transition-all hover:border-slate-600 shadow-sm"
          >
            <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
            </svg>
            <span>{googleLoading ? 'Connecting to Google...' : 'Continue with Google'}</span>
          </button>

          <div className="flex items-center justify-between mt-1 mb-4 text-[10px] text-slate-500">
            <span>Client ID: 23142964376...apps.googleusercontent.com</span>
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
            <span className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">Or with credentials</span>
            <div className="h-px bg-slate-800 flex-1" />
          </div>

          {/* Form with Phone/Email Toggle + Country Code */}
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {/* Input Type Selector */}
            <div className="flex items-center justify-between text-xs mb-1">
              <span className="text-slate-400 font-medium">Sign in with:</span>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setLoginMethod('email');
                    setValue('inputType', 'email');
                    setServerError(null);
                  }}
                  className={`font-semibold transition-colors ${loginMethod === 'email' ? 'text-indigo-400 underline' : 'text-slate-500 hover:text-slate-300'}`}
                >
                  Email
                </button>
                <span className="text-slate-700">|</span>
                <button
                  type="button"
                  onClick={() => {
                    setLoginMethod('phone');
                    setValue('inputType', 'phone');
                    setServerError(null);
                  }}
                  className={`font-semibold transition-colors ${loginMethod === 'phone' ? 'text-indigo-400 underline' : 'text-slate-500 hover:text-slate-300'}`}
                >
                  Phone Number (+91, etc.)
                </button>
              </div>
            </div>

            {loginMethod === 'email' ? (
              <div>
                <label className="form-label text-xs">Work Email Address</label>
                <div className="relative">
                  <input
                    type="email"
                    placeholder="name@company.com"
                    {...register('email')}
                    className="form-input text-sm pl-10"
                  />
                  <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                </div>
                {errors.email && <p className="form-error">{errors.email.message}</p>}
              </div>
            ) : (
              <div>
                <label className="form-label text-xs">Mobile Phone Number</label>
                <div className="flex gap-2">
                  {/* Country Code Picker (+91 India Default) */}
                  <div className="relative w-32 shrink-0">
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
                          {c.flag} {c.code}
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
            )}

            {/* Password */}
            <div>
              <label className="form-label text-xs">Password</label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  placeholder="••••••••••••"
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

            <button
              type="submit"
              disabled={isSubmitting}
              className={`w-full text-sm font-bold flex items-center justify-center gap-2 mt-6 py-3.5 rounded-xl transition-all shadow-lg ${
                activeTab === 'CLIENT'
                  ? 'bg-amber-600 hover:bg-amber-500 text-white shadow-amber-600/30'
                  : 'btn-primary'
              }`}
            >
              {isSubmitting ? (
                <span className="inline-flex items-center gap-2">
                  <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  Authorizing...
                </span>
              ) : (
                <>
                  <span>Sign In as {activeTab}</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-5 rounded-xl border border-slate-800/80 bg-slate-900/60 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                Role Demo Credentials (Click to Auto-Fill)
              </span>
            </div>
            <div className="grid grid-cols-1 gap-1.5 text-[11px] font-mono">
              {[
                { label: 'Admin', email: 'admin@quade.io', pass: 'admin123', tab: 'USER' as const },
                { label: 'Product Engineer', email: 'pe@quade.io', pass: 'pe123456', tab: 'USER' as const },
                { label: 'Team Lead', email: 'teamlead@quade.io', pass: 'lead123456', tab: 'USER' as const },
                { label: 'Project Manager', email: 'pm@quade.io', pass: 'pm123456', tab: 'USER' as const },
                { label: 'Common Engineer', email: 'engineer@quade.io', pass: 'eng123456', tab: 'USER' as const },
                { label: 'QC Reviewer', email: 'qc@quade.io', pass: 'qc123456', tab: 'USER' as const },
                { label: 'Client Portal', email: 'client@quade.io', pass: 'client123', tab: 'CLIENT' as const },
              ].map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setActiveTab(acc.tab);
                    setLoginMethod('email');
                    setValue('inputType', 'email');
                    setValue('email', acc.email, { shouldValidate: true });
                    setValue('password', acc.pass, { shouldValidate: true });
                    setServerError(null);
                  }}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/60 hover:bg-indigo-500/15 border border-slate-800/70 hover:border-indigo-500/40 text-left transition"
                >
                  <span className="font-sans font-semibold text-slate-300">{acc.label}</span>
                  <span className="text-slate-400 truncate">
                    {acc.email} / <span className="text-indigo-400">{acc.pass}</span>
                  </span>
                </button>
              ))}
            </div>
          </div>

          <div className="mt-4 text-center text-xs text-slate-400">
            Need an account?{' '}
            <Link to="/auth/register" className="text-indigo-400 font-semibold hover:underline">
              Register with OTP &amp; Country Code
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
              {/* Google Brand Header */}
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

              {/* Account list from user Figma Frame 2 */}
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

              {/* Use another account option */}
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

              {/* Modal actions */}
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
    </div>
  );
}
