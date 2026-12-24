import html
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Tuple
import httpx
from backend.app.config import get_settings
from backend.app.models import JobPosting

logger = logging.getLogger(__name__)


def build_digest_content(report_date: str, jobs: List[JobPosting], stats: dict) -> Tuple[str, str, str]:
    """
    Returns (subject, plain_text_body, html_body).
    Handles both matching jobs list and the 'no suitable opportunities found' notification.
    """
    count = len(jobs)
    subject = (
        f"AIAuto Hire Daily Digest ({report_date}): {count} Matching Fresher Job{'s' if count != 1 else ''}"
        if count > 0
        else f"AIAuto Hire Daily Digest ({report_date}): No Suitable Opportunities Found"
    )

    lines = [
        f"AIAuto Hire Daily Job Report - {report_date} (IST)",
        "=" * 56,
        f"Collected: {stats.get('total_collected', 0)} | Duplicates Removed: {stats.get('total_duplicates', 0)} | Rejected: {stats.get('total_rejected', 0)} | Shortlisted: {count}",
        "",
    ]

    if count == 0:
        lines.append(
            "No suitable opportunities matching your resume (>= 60% score) and fresher eligibility criteria were identified during this reporting period."
        )
        html_cards = """
        <div style="padding:20px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;color:#334155;">
          <p style="margin:0;">No suitable opportunities matching your resume (<strong>&ge; 60%</strong> score) and fresher eligibility criteria were identified during this reporting period.</p>
        </div>
        """
    else:
        cards = []
        for idx, job in enumerate(jobs, start=1):
            skills_str = ", ".join((job.required_skills or [])[:10]) or "Not specified"
            official_link = job.official_apply_url if job.link_verified else ""
            lines.extend([
                f"{idx}. {job.company_name} — {job.job_title}",
                f"   Location: {job.location}",
                f"   Required Skills: {skills_str}",
                f"   Experience: {job.experience_text}",
                f"   Eligibility: {job.eligibility_status}",
                f"   Match Score: {job.match_score:.1f}%",
                f"   Why It Matches: {job.match_reason}",
                f"   Official Link: {official_link if official_link else 'Official link could not be verified'}",
                "",
            ])
            link_html = (
                f'<a href="{html.escape(official_link)}" style="display:inline-block;padding:8px 14px;background:#2563eb;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:600;">Apply on Official Site &rarr;</a>'
                if official_link
                else '<span style="color:#b45309;font-size:13px;">&#9888; Official application link could not be verified (unverified link withheld)</span>'
            )
            cards.append(f"""
            <div style="margin-bottom:16px;padding:16px;border:1px solid #e2e8f0;border-radius:10px;background:#ffffff;">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 style="margin:0;color:#0f172a;font-size:17px;">{idx}. {html.escape(job.company_name)} &mdash; {html.escape(job.job_title)}</h3>
                <span style="background:#dcfce7;color:#166534;padding:4px 10px;border-radius:999px;font-size:13px;font-weight:700;">{job.match_score:.1f}% Match</span>
              </div>
              <p style="margin:8px 0;color:#475569;font-size:14px;">
                <strong>Location:</strong> {html.escape(job.location)} &nbsp;|&nbsp;
                <strong>Experience:</strong> {html.escape(job.experience_text)} &nbsp;|&nbsp;
                <strong>Eligibility:</strong> {html.escape(job.eligibility_status)}
              </p>
              <p style="margin:6px 0;color:#334155;font-size:14px;"><strong>Required Skills:</strong> {html.escape(skills_str)}</p>
              <p style="margin:6px 0 12px 0;color:#334155;font-size:14px;"><strong>Why It Matches:</strong> {html.escape(job.match_reason)}</p>
              {link_html}
            </div>
            """)
        html_cards = "\n".join(cards)

    html_body = f"""
    <html>
      <body style="font-family:Arial,Helvetica,sans-serif;background:#f1f5f9;margin:0;padding:24px;">
        <div style="max-width:720px;margin:0 auto;background:#ffffff;border-radius:12px;padding:24px;border:1px solid #e2e8f0;">
          <h2 style="margin:0 0 6px 0;color:#0f172a;">AIAuto Hire Daily Job Digest</h2>
          <p style="margin:0 0 18px 0;color:#64748b;font-size:14px;">Report Date: {html.escape(report_date)} (Asia/Kolkata &bull; 8:00 PM IST)</p>
          <div style="padding:12px 16px;background:#eff6ff;border-radius:8px;margin-bottom:20px;color:#1e3a8a;font-size:14px;">
            <strong>Collected:</strong> {stats.get('total_collected', 0)} &nbsp;|&nbsp;
            <strong>Duplicates Removed:</strong> {stats.get('total_duplicates', 0)} &nbsp;|&nbsp;
            <strong>Rejected:</strong> {stats.get('total_rejected', 0)} &nbsp;|&nbsp;
            <strong>Shortlisted:</strong> {count}
          </div>
          {html_cards}
          <p style="margin-top:24px;font-size:12px;color:#94a3b8;">Sent automatically by AIAuto Hire Cloud Agent. Only verified official company application links are shown as official.</p>
        </div>
      </body>
    </html>
    """
    return subject, "\n".join(lines), html_body


def send_email(recipient: str, subject: str, plain_text: str, html_body: str) -> Tuple[str, str]:
    """
    Returns (status, error_message) where status is 'sent', 'console_logged', or 'failed'.
    """
    settings = get_settings()
    provider = settings.EMAIL_PROVIDER.lower().strip()

    if provider == "console" or not recipient:
        logger.info("[EMAIL DIGEST - CONSOLE]\nTo: %s\nSubject: %s\n%s", recipient or "(none)", subject, plain_text)
        return "console_logged", "" if recipient else "No recipient email configured; logged to console."

    if provider == "resend":
        if not settings.RESEND_API_KEY:
            return "failed", "RESEND_API_KEY is not configured."
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": settings.EMAIL_FROM,
                        "to": [recipient],
                        "subject": subject,
                        "text": plain_text,
                        "html": html_body,
                    },
                )
                resp.raise_for_status()
            return "sent", ""
        except Exception as exc:
            logger.exception("Resend email failed")
            return "failed", str(exc)

    if provider == "smtp":
        if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
            return "failed", "SMTP_USER or SMTP_PASSWORD is not configured."
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = settings.EMAIL_FROM
            msg["To"] = recipient
            msg.attach(MIMEText(plain_text, "plain", "utf-8"))
            msg.attach(MIMEText(html_body, "html", "utf-8"))

            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
                if settings.SMTP_USE_TLS:
                    server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.SMTP_USER, [recipient], msg.as_string())
            return "sent", ""
        except Exception as exc:
            logger.exception("SMTP email failed")
            return "failed", str(exc)

    return "failed", f"Unsupported EMAIL_PROVIDER: {provider}"
