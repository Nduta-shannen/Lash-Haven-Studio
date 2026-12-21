# Hosting Lash Haven Studio on Render

This project is prepared for Render, but it is not publicly deployed yet. Keep M-Pesa in Sandbox until Safaricom approves a production shortcode and issues production credentials.

## Before creating the Render service

1. Create a GitHub repository. Choose **Private** while the project is under development.
2. Push this project to GitHub only after confirming `.env`, `db.sqlite3`, `media/`, and `venv/` are excluded by `.gitignore`.
3. Create a Render PostgreSQL database and a Render Web Service connected to the repository.

## Render Web Service settings

- Runtime: Python
- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
- Start command: `gunicorn config.wsgi:application`

The `Procfile` contains the same start command for hosts that use it.

## Environment variables

Set these in the Render Web Service's Environment page. Do not commit values to GitHub.

- `DJANGO_DEBUG=False`
- `DJANGO_SECRET_KEY`: generate a fresh, random value for production; do not reuse the development key.
- `DATABASE_URL`: Render PostgreSQL's **internal** connection URL.
- `RENDER_EXTERNAL_HOSTNAME`: Render normally supplies this automatically. If it does not, set it to the service hostname without `https://`.
- `CSRF_TRUSTED_ORIGINS`: `https://<your-render-hostname>`; add your custom domain origin too when configured.
- `MPESA_ENVIRONMENT=sandbox`
- `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, `MPESA_SHORTCODE`, `MPESA_PASSKEY`: use sandbox values only for the first deployment.
- `MPESA_CALLBACK_TOKEN`: a fresh, long random token. Keep it private.
- `MPESA_CALLBACK_URL`: `https://<your-render-hostname>/payments/callback/<same-token>/`.
- `MPESA_TRANSACTION_TYPE=CustomerPayBillOnline`
- `TECHNICIAN_API_KEY`: a long random key shared only with the separately hosted technician portal. Keep it private and do not send it to browsers or customers.
- `SECURE_SSL_REDIRECT=True`

After the first deploy, use Render Shell to run `python manage.py migrate`, then create an administrator with `python manage.py createsuperuser`. Confirm the site and admin work over HTTPS before testing the Daraja sandbox callback.

### Temporary admin password recovery when Shell is unavailable

Set `ADMIN_RECOVERY_USERNAME` to the exact username to use for the hosted admin account and `ADMIN_RECOVERY_TOKEN` to a long, unique random value in the web service's Environment settings, then deploy. Generate a token locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`; do not share or commit it. Open `https://<your-render-hostname>/admin-recovery/`, enter that token and a new password, and submit over HTTPS. The page only works while both environment variables are set. It resets and grants admin access to the configured account, or creates that superuser if it does not exist. After a successful reset, immediately remove both variables and redeploy; the recovery page will then return 404. Never put the recovery token or password in GitHub or share them.

## Uploaded lash photos

The existing uploads are in the local `media/` directory, which is intentionally excluded from Git. Render's ordinary service filesystem is ephemeral, so uploaded photos will not reliably survive deploys and existing local photos are not copied automatically. Before using the hosted gallery/catalog with real customer traffic, configure persistent object storage (for example Cloudinary or an S3-compatible service) and upload the lash photos there. Do not assume the local `media/` folder is backed up by Git.

## Before accepting real payments

- Keep `MPESA_ENVIRONMENT=sandbox` until the business has a Safaricom-approved PayBill or Till and production Daraja access.
- Configure a stable HTTPS callback on the production domain; do not use ngrok for production.
- After production credentials are issued, set production credentials in Render's environment and deliberately set `MPESA_ENVIRONMENT=production`. Never put production credentials in GitHub or chat.
- Complete successful, cancelled, failed, duplicate-callback, and timeout tests before announcing real payments.

## Current limitations to resolve before public launch

- Appointment hours are fixed in settings (Monday-Saturday, 08:00-18:00); owner-editable hours, breaks, and blocked days are not built yet.
- Customer account/dashboard, booking cancellation and rescheduling workflows are not complete.
- Configure a real email provider before relying on booking email confirmations.
- Run `python manage.py check --deploy` against the actual Render environment and address all resulting deployment warnings.
