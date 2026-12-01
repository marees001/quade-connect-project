import smtplib
from typing import Optional, Tuple
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.core.config import settings


def send_notification_email(to_email: str, subject: str, body: str) -> Tuple[str, Optional[str]]:
    """Send a plain notification email. Returns (status, error).

    status is "sent" (real SMTP delivery), "logged" (no SMTP configured; printed to the
    server console for local dev) or "failed" (SMTP error text in ``error``).
    """
    if not settings.SMTP_HOST or not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        print("\n[QUADE CONNECT MOCK EMAIL TRANSPORT - NOTIFICATION]")
        print(f"To: {to_email}\nSubject: {subject}\n{body}\n")
        return "logged", None
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>"
        msg["To"] = to_email
        msg.attach(MIMEText(body, "plain"))
        if settings.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10)
        else:
            server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10)
            server.starttls()
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.EMAILS_FROM_EMAIL, to_email, msg.as_string())
        server.quit()
        return "sent", None
    except Exception as exc:  # noqa: BLE001 - surfaced into email_log.error_message
        return "failed", str(exc)[:500]


def send_real_email_otp(to_email: str, otp_code: str, user_name: str = "Member") -> bool:
    """
    Sends a real-time cryptographic OTP code to the user's email inbox using SMTP.
    Works with Gmail App Passwords, Outlook, Resend, SendGrid, Amazon SES, or custom SMTP servers.
    If SMTP credentials are not configured in environment, safely logs code to terminal and returns True.
    """
    if not settings.SMTP_HOST or not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        print(f"\n========================================================")
        print(f"[QUADE CONNECT MOCK EMAIL TRANSPORT]")
        print(f"To: {to_email}")
        print(f"Subject: Your QUADE CONNECT Verification Code: {otp_code}")
        print(f"Code: {otp_code} (Valid for 5 minutes)")
        print(f"Note: Configure SMTP_HOST, SMTP_USER, SMTP_PASSWORD to send to real inboxes.")
        print(f"========================================================\n")
        return True

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"Your Verification Code: {otp_code} — QUADE CONNECT"
        msg["From"] = f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>"
        msg["To"] = to_email

        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
          <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #090d16; color: #ffffff; padding: 30px; }}
            .container {{ max-width: 520px; margin: 0 auto; background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 32px; }}
            .logo {{ font-size: 20px; font-weight: 800; color: #818cf8; margin-bottom: 24px; }}
            .code-box {{ background: #1e1b4b; border: 2px solid #6366f1; border-radius: 12px; padding: 20px; text-align: center; margin: 28px 0; }}
            .code {{ font-size: 36px; font-weight: 800; letter-spacing: 8px; color: #ffffff; font-family: monospace; }}
            .footer {{ font-size: 12px; color: #6b7280; margin-top: 32px; border-top: 1px solid #1f2937; padding-top: 16px; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="logo">⚡ QUADE CONNECT</div>
            <h2>Verify Your Account</h2>
            <p style="color: #9ca3af; font-size: 14px; line-height: 1.6;">
              Hello {user_name},<br>
              You recently requested to create or authorize your sovereign QUADE CONNECT workspace account.
            </p>
            <div class="code-box">
              <div style="font-size: 12px; text-transform: uppercase; color: #a5b4fc; margin-bottom: 8px; font-weight: 600;">One-Time Security Code</div>
              <div class="code">{otp_code}</div>
            </div>
            <p style="color: #9ca3af; font-size: 13px;">
              This code will expire in <strong>5 minutes</strong>. If you did not make this request, please disregard this transmission.
            </p>
            <div class="footer">
              QUADE CONNECT Sovereign Enterprise Platform &bull; 100% Data Sovereignty
            </div>
          </div>
        </body>
        </html>
        """

        part = MIMEText(html_content, "html")
        msg.attach(part)

        if settings.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT)
        else:
            server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT)
            server.starttls()

        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.EMAILS_FROM_EMAIL, to_email, msg.as_string())
        server.quit()
        print(f"[EMAIL SUCCESS] Real-time OTP dispatched to {to_email}")
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] Failed to send email to {to_email}: {e}")
        return False

