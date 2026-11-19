# M-Pesa Sandbox Setup

This project uses Safaricom Daraja sandbox credentials only. Never put live keys in this development project, and never send credentials or M-Pesa PINs in chat.

## Configure credentials

1. Create a Daraja sandbox app in the Safaricom developer portal and use its sandbox consumer key, consumer secret, and STK passkey.
2. In the project folder, copy `.env.example` to `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Edit `.env` locally and fill `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, and `MPESA_PASSKEY`. Keep the sandbox shortcode `174379` unless your sandbox app specifies otherwise.
4. Set `MPESA_CALLBACK_TOKEN` to a long random value. Put that exact value at the end of `MPESA_CALLBACK_URL`, for example `https://your-public-host/payments/callback/your-long-random-value/`.

The `.env` file is listed in `.gitignore` and should not be committed.

## Make the callback reachable

Safaricom cannot call a `localhost` URL. For local testing, expose port `8001` using a public HTTPS tunnel such as ngrok, then set `MPESA_CALLBACK_URL` to the tunnel's HTTPS address plus `/payments/callback/<same-token>/`. Keep the development server and tunnel running while testing.

Restart Django after editing `.env`. Open a service, select a future date and time, submit the booking, then use **Pay deposit**. The sandbox prompt should arrive on the sandbox test phone. The customer enters their PIN only in the M-Pesa prompt.

## Verification behavior

- The site stores every STK attempt, checkout identifiers, callback result, and receipt reference.
- A callback must match its secret URL token, merchant request ID, checkout request ID, amount, and phone number.
- The backend then queries the STK request with Safaricom. Only a verified successful result confirms the appointment.
- Failed attempts can be retried while the 15-minute appointment hold is active.
- If the STK request itself times out before a checkout ID is returned, the page warns the customer not to retry immediately to avoid a possible duplicate prompt.
- Tests mock Daraja responses; they do not send real requests to Safaricom.
