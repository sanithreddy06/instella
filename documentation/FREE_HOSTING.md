# Instella on Cloudflare Pages, Render and Neon

This configuration starts an empty, invitation-only production workspace. Do not upload the developer database, local .env files, demo passwords or screenshots. The free tiers have limited capacity and availability. Use this for a small pilot only. Review privacy, backups and institutional requirements before loading student records.

## Avoiding bills

Use Cloudflare Pages Free for static assets, one Render Free web service in a free workspace with no payment method, Neon Free and Brevo Free. Check existing subscriptions first. Keep paid upgrades, automatic top-ups, paid add-ons and metered AI providers disabled. If a provider requires payment details, stop and review the alternative. Free limits can interrupt service. Render Free sleeps after 15 idle minutes. Do not set up keep-alive pings. Use Neon instead of Render Free Postgres, which expires after 30 days.

## Setup order

1. Connect the GitHub repository to Cloudflare Pages. Select the deployment branch, root directory `frontend`, build command `npm run build`, output directory `dist`, and Node 22. Use the assigned HTTPS production pages.dev origin without a trailing slash. The first build reserves the frontend address. Login requires step 4.
2. Create an empty Neon Free PostgreSQL database near the Render service. Keep scale-to-zero enabled. Copy the direct, unpooled PostgreSQL connection URI with SSL enabled into Render only. Create a Brevo Free SMTP key and verify the sender address. Use the SMTP login, which can differ from the sender address.
3. In Render, choose New → Blueprint, connect this repository and select the same branch with `render.yaml`. Check the service shows Free before applying. Enter `DATABASE_URL` from Neon, `PUBLIC_APP_URL` from Pages, `EMAIL_FROM` as the verified sender, and Brevo's `SMTP_USERNAME` and `SMTP_PASSWORD` (SMTP key). The API uses STARTTLS on port 2525, one worker, a generated signing secret and automatic migrations. Never enter backend secrets in Pages. Use the actual Render URL, which may have a suffix.
4. Set Pages production variable `VITE_API_ORIGIN` to the HTTPS Render origin without a path, then rebuild Pages. Never add /api/v1 to this value. Check `/health` and `/ready` on Render, and check `/api/v1/auth/demo` returns enabled false. Visit /login on Pages. Verify that API requests go to the correct Render service and that the demo selector is absent.
5. Only after checking both URLs and the SMTP sender, add `INITIAL_ADMIN_EMAIL` and optionally `INITIAL_ADMIN_NAME` in Render, save and deploy. The first launch on an empty database sends one private invitation. Accept the email within 72 hours, then remove both initial admin variables. Changing these variables cannot create a second admin. Verify password reset and review legal documents before inviting users.
6. Render automatic deployments are disabled to control build usage. Deploy later updates manually and keep Pages and Render on matching revisions. Back up Neon before migrating. Render's filesystem is ephemeral. Only PostgreSQL records persist.

## Checks and limits

- [Cloudflare Pages](https://developers.cloudflare.com/pages/platform/limits/)
- [Render Free](https://render.com/docs/free)
- [Neon Free](https://neon.com/pricing)
- [Brevo SMTP ports](https://help.brevo.com/hc/en-us/articles/10905415650322-Which-SMTP-port-should-I-use-Port-587-465-or-2525)

The readiness check confirms database connectivity, not mail delivery. Confirm a real invitation arrives before onboarding. Local academic calculations and document search remain available with their data. Gemini generation is off. In-memory rate limiting resets on restart. Review logs and provider quotas regularly.
