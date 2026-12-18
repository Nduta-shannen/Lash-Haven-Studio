# Technician portal

This is a separate Django project in `technician_portal/`. It uses its own staff login and database, and reads or updates booking data only through the main site's authenticated technician API. It does not expose the main site's database to the portal.

## Local setup

1. Install the portal dependencies from the repository root:

   ```powershell
   python -m pip install -r technician_portal\requirements.txt
   ```

2. Copy the portal environment template:

   ```powershell
   Copy-Item technician_portal\.env.example technician_portal\.env
   ```

3. Create a long random API key:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

4. Add the same key as `TECHNICIAN_API_KEY` in the main project's `.env` and `technician_portal\.env`. Keep both `.env` files private and never commit or share the key.

5. Apply the main site's migrations from the repository root:

   ```powershell
   python manage.py migrate
   ```

6. In one PowerShell window, start the main website:

   ```powershell
   python manage.py runserver 127.0.0.1:8000
   ```

7. In another window, create the portal's local database and staff login:

   ```powershell
   Set-Location technician_portal
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver 127.0.0.1:8001
   ```

8. Open `http://127.0.0.1:8001/` and sign in with the portal account. The portal calls `http://127.0.0.1:8000` by default.

The portal login must belong to a staff user. Create staff users through the portal's `/admin/` area or the `createsuperuser` command.

## Deployment

Deploy the main website and portal as separate services. Set the portal service's root directory to `technician_portal`, use `pip install -r requirements.txt && python manage.py collectstatic --noinput` as its build command, and start with its `Procfile`. Configure:

- `PORTAL_DEBUG=False`, a unique `PORTAL_SECRET_KEY`, `PORTAL_ALLOWED_HOSTS`, and the portal's own `PORTAL_DATABASE_URL`.
- `MAIN_SITE_API_URL` to the main site's HTTPS origin.
- The same long `TECHNICIAN_API_KEY` on both services. Keep it in the server environment only; it is never sent to the browser.
- Run `python manage.py migrate` once for the main site and once from the portal project directory for its user database. Create a portal staff user with `createsuperuser`.

The technician portal can view M-Pesa status and receipts, but cannot change M-Pesa payment records. Offline payments are stored separately and require an explicit appointment confirmation. Cancelling an appointment preserves payment history and does not issue refunds. The portal blocks cancellation, rescheduling, or offline payment entry while an M-Pesa prompt is still pending to reduce duplicate-charge risk.
