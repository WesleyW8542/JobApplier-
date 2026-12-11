# Connect Gmail or Outlook for local development

JobApplier uses the provider’s browser consent screen. Save client secrets in the
gitignored root `.env`. Open JobApplier at `http://localhost:3000` so its session
cookie is available when the provider returns to the app. If you change the origin,
set `EMAIL_OAUTH_ORIGIN` and add the same origin to `CORS_ORIGINS`.

## Gmail

1. Create or select a project in [Google Cloud Console](https://console.cloud.google.com/).
   Enable the Gmail API under **APIs & Services → Library**.
2. Open **Google Auth Platform**. Fill in **Branding**. Under **Audience**, pick
   **External** for a personal Gmail account, leave the app in **Testing**, and add
   the account you intend to connect as a test user.
3. Under **Data Access**, add `https://www.googleapis.com/auth/gmail.readonly`.
4. Under **Clients**, create a **Web application** OAuth client. Add this exact
   authorized redirect URI:
   `http://localhost:3000/api/email/gmail/callback`.
5. Set `GMAIL_CLIENT_ID` and `GMAIL_CLIENT_SECRET` in `.env`, restart the backend,
   then use **Email Connections → Connect Gmail**.
6. Approve the read-only grant, return to the app, and select **Check connection**.
   A Testing app with the Gmail scope generally requires reconnection after seven days.

[Google OAuth web server setup](https://developers.google.com/identity/protocols/oauth2/web-server) ·
[Google Auth Platform audience and testing](https://support.google.com/cloud/answer/15549945)

## Outlook and Hotmail

1. In [Microsoft Entra admin center](https://entra.microsoft.com/), open
   **App registrations → New registration**.
2. Select **Accounts in any organizational directory and personal Microsoft accounts**
   if you want support for both work and personal accounts. Under **Authentication**,
   add a **Web** platform using `http://localhost:3000/api/email/outlook/callback`.
3. Under **API permissions**, add Microsoft Graph delegated `Mail.Read` and
   `User.Read`. JobApplier also requests the `offline_access` OAuth scope.
4. Under **Certificates & secrets**, create a client secret and copy its **Value**.
   Set `OUTLOOK_CLIENT_ID` to the **Application (client) ID** and
   `OUTLOOK_CLIENT_SECRET` to the secret value in `.env`.
5. Restart the backend. Use **Email Connections → Connect Outlook** and then
   **Check connection**. A work or school tenant may require its administrator to
   approve the delegated permissions.

[Microsoft authorization code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) ·
[Microsoft redirect URI rules](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url)

## Send application updates and review alerts

Set `SMTP_HOST`, `SMTP_FROM`, and your mail service's port and credentials in the gitignored
root `.env`. Use STARTTLS on port 587 or implicit TLS on port 465 as required by your
mail service. Restart the backend and background worker to load the settings.

On **Reports**, turn on **Daily report** and the application alert option. Select
**Also email them to** to enable delivery to your JobApplier account email. The daily
message lists recent submissions and any drafts waiting for review. Alerts link to the
Applications page. Read-only Gmail and Outlook consent is used for incoming messages.


Gmail disconnect attempts to revoke the grant before deleting JobApplier’s tokens.
Outlook disconnect deletes JobApplier’s tokens locally. To remove the Microsoft
consent grant too, remove JobApplier from your Microsoft account or work account’s
app permissions.
