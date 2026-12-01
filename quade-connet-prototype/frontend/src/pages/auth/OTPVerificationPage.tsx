import React, { useState, useEffect, useRef } from 'react';
import { useLocation, useNavigate, Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Layers, ShieldCheck, ArrowRight, RotateCw, AlertCircle, CheckCircle2 } from 'lucide-react';
import { authAPI, tokenManager } from '../../lib/api';

export default function OTPVerificationPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = (location.state as { email?: string; phone?: string; demo_code?: string }) || {};

  const emailAddress = state.email || sessionStorage.getItem('qc_pending_otp_email') || '';
  const [digits, setDigits] = useState(['', '', '', '', '', '']);
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const [countdown, setCountdown] = useState(300); // 5 minutes TTL
  const [demoCode, setDemoCode] = useState<string | null>(state.demo_code || null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [resendStatus, setResendStatus] = useState<string | null>(null);

  // Auto-fill demo code if provided in development mode
  useEffect(() => {
    if (state.email) {
      sessionStorage.setItem('qc_pending_otp_email', state.email);
    }
  }, [state.email]);

  useEffect(() => {
    if (demoCode && demoCode.length === 6) {
      setDigits(demoCode.split(''));
    }
  }, [demoCode]);

  // Timer countdown
  useEffect(() => {
    if (countdown <= 0) return;
    const timer = setInterval(() => setCountdown((prev) => prev - 1), 1000);
    return () => clearInterval(timer);
  }, [countdown]);

  // Handle single digit input
  const handleChange = (index: number, value: string) => {
    if (value.length > 1) {
      // Handle paste
      const pastedDigits = value.slice(0, 6).split('');
      const newDigits = [...digits];
      pastedDigits.forEach((char, i) => {
        if (i < 6) newDigits[i] = char;
      });
      setDigits(newDigits);
      const nextIdx = Math.min(pastedDigits.length, 5);
      inputRefs.current[nextIdx]?.focus();
      return;
    }

    const newDigits = [...digits];
    newDigits[index] = value;
    setDigits(newDigits);

    if (value && index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
  };

  const fullOTP = digits.join('');

  const handleVerify = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!emailAddress) {
      setServerError('Missing pending email address. Please restart registration.');
      return;
    }
    if (fullOTP.length !== 6) {
      setServerError('Please enter all 6 digits of the OTP code.');
      return;
    }

    setServerError(null);
    setIsSubmitting(true);
    try {
      const res = await authAPI.verifyOTP({
        email: emailAddress,
        otp: fullOTP,
      });

      const role = (res.user?.role || res.role || 'USER').toUpperCase();
      const name = res.user?.name || res.name || 'User';

      sessionStorage.removeItem('qc_pending_otp_email');
      tokenManager.set(res.access_token);
      if ((res as any).refresh_token) tokenManager.setRefresh((res as any).refresh_token);
      tokenManager.setUserRole(role);
      tokenManager.setUserName(name);

      navigate(role === 'CLIENT' ? '/dashboard/client' : '/dashboard/admin');
    } catch (err: any) {
      setServerError(err.message || 'OTP verification failed. Check code or request a new one.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResend = async () => {
    if (!emailAddress || isResending) return;
    setServerError(null);
    setResendStatus(null);
    setIsResending(true);
    try {
      const res = await authAPI.resendOTP({ email: emailAddress });
      setCountdown(res.expires_in_seconds || 300);
      if (res.demo_verification_code && res.demo_verification_code.length === 6) {
        setDemoCode(res.demo_verification_code);
        setDigits(res.demo_verification_code.split(''));
      }
      setResendStatus(res.message || 'New 6-digit verification code sent.');
    } catch (err: any) {
      setServerError(err.message || 'Could not resend verification code. Please register again.');
    } finally {
      setIsResending(false);
    }
  };

  const minutes = Math.floor(countdown / 60);
  const seconds = countdown % 60;

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col justify-center items-center px-4 relative overflow-hidden py-12">
      {/* Background Lighting */}
      <div className="absolute top-[-10rem] left-1/2 -translate-x-1/2 w-[40rem] h-[30rem] bg-indigo-600/15 blur-[140px] rounded-full pointer-events-none" />
      <div className="absolute bottom-[-10rem] right-[-10rem] w-[35rem] h-[30rem] bg-violet-600/15 blur-[140px] rounded-full pointer-events-none" />

      {/* Brand Header */}
      <motion.div
        initial={{ opacity: 0, y: -20 }}
        animate={{ opacity: 1, y: 0 }}
        className="mb-8 text-center"
      >
        <Link to="/" className="inline-flex items-center gap-3 group">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-indigo-600 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/30 ring-1 ring-white/20 group-hover:scale-105 transition-transform">
            <Layers className="w-6 h-6 text-white" />
          </div>
          <div className="text-left">
            <span className="font-black text-2xl tracking-tight text-white block">QUADE CONNECT</span>
            <span className="text-[11px] tracking-widest text-slate-400 uppercase font-semibold">Production Enterprise OS</span>
          </div>
        </Link>
      </motion.div>

      {/* OTP Card */}
      <motion.div
        initial={{ opacity: 0, scale: 0.96 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.3 }}
        className="w-full max-w-md glass-card bg-slate-900/85 border border-slate-800 p-8 shadow-2xl relative z-10 text-center"
      >
        <div className="w-14 h-14 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 mx-auto flex items-center justify-center mb-5">
          <ShieldCheck className="w-7 h-7" />
        </div>

        <h1 className="text-2xl font-black text-white">Cryptographic OTP Gate</h1>
        <p className="text-xs text-slate-400 mt-2">
          Enter the 6-digit verification code transmitted to{' '}
          <strong className="text-slate-200">{emailAddress || 'your communication channel'}</strong>
        </p>

        {!emailAddress && (
          <div className="my-5 p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs text-left space-y-2">
            <div className="flex items-start gap-2.5">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>Pending registration email was not found. Please start registration again to receive a 6-digit OTP.</span>
            </div>
            <Link to="/auth/register" className="inline-block text-indigo-400 font-semibold hover:underline">
              &larr; Back to Registration
            </Link>
          </div>
        )}

        {demoCode && (
          <div className="my-4 px-3.5 py-2.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-xs flex items-center justify-between">
            <span>Local Dev Verification Code:</span>
            <span className="font-mono font-bold tracking-widest text-white">{demoCode}</span>
          </div>
        )}

        {serverError && (
          <div className="my-5 p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-start gap-2.5 text-left">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{serverError}</span>
          </div>
        )}

        {resendStatus && (
          <div className="my-5 p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs flex items-center gap-2.5 text-left">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{resendStatus}</span>
          </div>
        )}

        {/* 6 Digit Inputs */}
        <form onSubmit={handleVerify} className="my-8">
          <div className="flex justify-center gap-2 sm:gap-3">
            {digits.map((digit, idx) => (
              <input
                key={idx}
                ref={(el) => (inputRefs.current[idx] = el)}
                type="text"
                inputMode="numeric"
                maxLength={1}
                value={digit}
                onChange={(e) => handleChange(idx, e.target.value)}
                onKeyDown={(e) => handleKeyDown(idx, e)}
                className="w-11 h-14 sm:w-12 sm:h-16 text-center text-2xl font-mono font-bold bg-slate-950/80 border-2 border-slate-800 rounded-xl text-white focus:outline-none focus:border-indigo-500 focus:bg-slate-900 transition-all shadow-inner"
                autoFocus={idx === 0}
              />
            ))}
          </div>

          <div className="mt-6 flex items-center justify-between text-xs text-slate-400">
            <span>
              Expires in:{' '}
              <span className="font-mono font-bold text-indigo-400">
                {String(minutes).padStart(2, '0')}:{String(seconds).padStart(2, '0')}
              </span>
            </span>
            <button
              type="button"
              onClick={handleResend}
              disabled={!emailAddress || isResending}
              className="text-indigo-400 hover:text-indigo-300 disabled:opacity-50 font-semibold flex items-center gap-1.5"
            >
              <RotateCw className={`w-3.5 h-3.5 ${isResending ? 'animate-spin' : ''}`} />
              <span>{isResending ? 'Sending...' : 'Resend Code'}</span>
            </button>
          </div>

          <button
            type="submit"
            disabled={!emailAddress || isSubmitting || fullOTP.length !== 6}
            className="w-full btn-primary text-sm flex items-center justify-center gap-2 mt-6 py-3.5"
          >
            {isSubmitting ? (
              <span className="inline-flex items-center gap-2">
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Validating &amp; Creating DB Record...
              </span>
            ) : (
              <>
                <span>Verify OTP &amp; Authorize</span>
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </form>

        <p className="text-[11px] text-slate-500 mt-4 leading-relaxed">
          Local Development Notice: Check the FastAPI terminal log for the generated 6-digit OTP code (mock transport mode).
        </p>
      </motion.div>
    </div>
  );
}
