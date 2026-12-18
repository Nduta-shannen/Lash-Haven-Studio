# M-Pesa Sandbox Setup

This project uses Safaricom Daraja sandbox credentials only. Never put live keys in this development project, and never send credentials or M-Pesa PINs in chat.

## Configure credentials

1. Create a Daraja sandbox app in the Safaricom developer portal and use its sandbox consumer key, consumer secret, and STK passkey.
2. In the project folder, copy `.env.example` to `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Edit `.env` locally and fill `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, and `MPESA_PASSKEY`. Keep the sandbox shortcode `174379` unless your sandbox app specifies otherwise.
4. Set `MPESA_CALLBACK_TOKEN` to a long random value. `MPESA_CALLBACK_URL` is not issued by Daraja; build it from your public HTTPS site address and this app's callback route, using the same token, for example `https://your-public-host/payments/callback/your-long-random-value/`.

The `.env` file is listed in `.gitignore` and should not be committed.

## Make the callback reachable

Safaricom cannot call a `localhost` URL. For local testing:

1. Start Django on port `8000` with `python manage.py runserver 127.0.0.1:8000`.
2. In another terminal, start an HTTPS tunnel to that port with `ngrok http 8000`.
3. Use the public HTTPS forwarding address shown by ngrok as the host in `MPESA_CALLBACK_URL`, followed by `/payments/callback/<same-token>/`. For example, if ngrok shows `https://example.ngrok-free.app`, use `https://example.ngrok-free.app/payments/callback/<same-token>/`.

The token in the URL path must exactly match `MPESA_CALLBACK_TOKEN`. Keep the development server and tunnel running while testing.

Restart Django after editing `.env`. Open a service, select a future date and time, submit the booking, then use **Pay deposit**. The sandbox prompt should arrive on the sandbox test phone. The customer enters their PIN only in the M-Pesa prompt.

## Verification behavior

- The site stores every STK attempt, checkout identifiers, callback result, and receipt reference.
- A callback must match its secret URL token, merchant request ID, checkout request ID, amount, and phone number.
- The backend then queries the STK request with Safaricom. Only a verified successful result confirms the appointment.
- Failed attempts can be retried while the 15-minute appointment hold is active.
- If the STK request itself times out before a checkout ID is returned, the page warns the customer not to retry immediately to avoid a possible duplicate prompt.
- Tests mock Daraja responses; they do not send real requests to Safaricom.
