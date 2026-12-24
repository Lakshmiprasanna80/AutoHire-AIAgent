# System Architecture

```mermaid
flowchart LR
    TG["50-100 Telegram IT Job Channels"] --> W["Persistent Telethon Worker"]
    W -->|"POST /api/jobs/ingest"| API["FastAPI Cloud Backend"]
    API --> JD["JD Extractor & Redirect Follower"]
    JD --> DD["Duplicate Detector"]
    DD --> AI["AI Resume Matcher + Fresher Eligibility Check"]
    AI --> LV["Official Application Link Verifier"]
    LV --> DB[("PostgreSQL Database")]
    SCH["Scheduler (8:00 PM IST / Asia/Kolkata)"] -->|"POST /api/reports/send-now"| API
    API --> MAIL["Email Service (Resend / SMTP)"]
    EXT["Chrome Extension (Manifest V3)"] <-->|"Secure REST API"| API
```

## Key Design Decisions

- **No Telegram-only forwarding:** Every shared URL is followed through redirects to extract the actual job description before matching.
- **Hard fresher eligibility gate:** Even a 100% technical skill match is rejected if mandatory experience exceeds `MAX_REQUIRED_EXPERIENCE_YEARS` (default `1.0` year) or if mandatory batch/qualification rules fail.
- **60% minimum threshold:** Only non-duplicate, eligible jobs scoring `>= 60%` are shortlisted for the 8:00 PM IST digest.
- **Strict official link verification:** Third-party aggregators and Telegram links are never labeled official. Only confirmed company domains or trusted ATS platforms (`greenhouse.io`, `lever.co`, `myworkdayjobs.com`, `ashbyhq.com`, etc.) pass verification.
- **24/7 Cloud Operation:** Backend, Telethon worker, PostgreSQL database, and `Asia/Kolkata` scheduler run independently in the cloud so your laptop can stay completely OFF.
