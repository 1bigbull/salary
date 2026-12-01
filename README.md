# CorpPay Vault — Corporate Salary Slip Creator

An enterprise-grade **Corporate Salary Slip Creator** built with Python and Streamlit, engineered for **maximum data security**, **permanent candidate profile persistence**, **customizable multi-column payroll workflows**, **big-corporate PDF generation**, and **automated SMTP email delivery**.

---

## Key Features

### 1. Maximum Security Architecture (`ID + Password`)
- **Argon2id Authentication**: Memory-hard password hashing (`time_cost=3`, `memory_cost=65536`, `parallelism=4`) with strong password complexity enforcement.
- **Brute-Force Lockout**: Automatic 5-minute account lock after 5 consecutive failed password attempts + security audit logging.
- **Per-User AES-256-GCM Envelope Encryption**: Every registered User ID receives a unique 256-bit Data Encryption Key (DEK) wrapped by their password-derived KEK (`PBKDF2-HMAC-SHA256`, 600,000 iterations). Candidate PAN, Bank Account No., IFSC, UAN/PF, ESIC, Email, Salary figures, and SMTP App Passwords are encrypted at rest with AAD binding.
- **One-Time Recovery Key**: A 24-character recovery key generated at account creation lets you reset a forgotten password without losing encrypted employee profiles.
- **AES-256 Password-Protected PDFs**: Optionally lock downloaded and emailed salary slip PDFs with Employee PAN, Employee ID, or a custom password.
- **Encrypted Portable Vault Backups**: Export and restore your full company configuration and saved profiles as an AES-256-GCM encrypted `.vault` file.

### 2. Permanent Candidate & Client Profiles (Smart Auto-Fill Columns)
- Save any candidate/employee profile once (Full Name, Designation, Department, Location, Bank Details, PAN, UAN, ESIC, Email, and default Earnings/Deductions amounts).
- A **saved profiles dropdown** lists all stored candidates. Selecting an employee instantly auto-fills all repeating corporate fields and default salary columns—simply adjust or enter the monthly amounts.
- **Export / Tax Invoice Creator**: Save Bill-To client profiles permanently, calculate `Due Date` automatically from `Due in (Days)`, convert `Total Value in Words` automatically, and generate/email clean PDFs.
- **Batch Columnar Payroll Sheet**: Edit multiple saved employees simultaneously in spreadsheet-style columns, download all payslips as a single **ZIP archive**, or dispatch payslips via email in bulk.
- **Customizable Columns**: Add, remove, or reorder Employee Summary columns, Earnings columns, and Deductions columns from the studio or Company Settings.

### 3. Big-Corporate Payslip PDF & Live Preview
- Authentic A4 corporate payslip layout with Company Logo, Registered Address, CIN/GST/TAN, Pay Period badge, Employee & Banking Summary grid, side-by-side Earnings & Deductions ledger, Indian Rupee (`₹`) Lakh/Crore formatting & amount-in-words (`Rupees ... Only`), digital signature upload, and compliance footer.
- Live pixel-accurate preview inside the app before downloading or sending.

### 4. One-Click PDF Download & Automated Email Dispatch
- **PDF Download Option**: Instant single-click download (`st.download_button`).
- **Automated Email Send Option**: Enter Sender Email, Receiver Email, and App Password (auto-detects Gmail, Outlook/Office365, Zoho, Yahoo, or custom SMTP) to send the corporate email with the PDF payslip attached automatically.

---

## Project Structure

```text
├── app.py                        # Main Streamlit application & UI workflows
├── requirements.txt              # Python dependencies for local & Streamlit Cloud
├── assets/
│   └── fonts/                    # Open-source DejaVuSans TTF fonts for ₹ Unicode PDFs
├── src/
│   ├── __init__.py
│   ├── database.py               # Dual SQLite (local) / PostgreSQL (cloud) persistence
│   ├── emailer.py                # Authenticated TLS/SSL SMTP email & PDF dispatcher
│   ├── invoice_generator.py      # Corporate Export/Tax Invoice PDF & HTML preview
│   ├── payroll.py                # Indian/Intl currency formatting, words & calculations
│   ├── pdf_generator.py          # Corporate A4 Payslip PDF builder + HTML preview
│   └── security.py               # Argon2id, AES-256-GCM envelope crypto, PDF encryption
└── .streamlit/
    └── config.toml               # Theme & server security configuration
```

---

## Running Locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

---

## Publishing to GitHub & Streamlit Community Cloud

### Step 1: Push to GitHub
```bash
git init
git add .
git commit -m "Initial release: CorpPay Vault Corporate Salary Slip Creator"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
```

### Step 2: Deploy on Streamlit Community Cloud
1. Go to [https://share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. Click **Create app** -> select `<YOUR_USERNAME>/<YOUR_REPO>`, branch `main`, and main file `app.py`.
3. *(Recommended for permanent cloud persistence)* Open **Advanced settings -> Secrets** and add a free PostgreSQL database URL (e.g., from [Supabase](https://supabase.com) or [Neon](https://neon.tech)):
   ```toml
   DATABASE_URL = "postgresql://user:password@host:5432/dbname?sslmode=require"
   ```
   *(If no `DATABASE_URL` is configured, the app uses local SQLite and lets you export/import AES-256 encrypted `.vault` backups in Tab 5 so your profiles are never lost across cloud restarts.)*
4. Click **Deploy**!
