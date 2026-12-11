# Connect Gmail for local development

JobApplier uses the provider’s browser consent screen. Save client secrets in the
gitignored root `.env`. Open JobApplier at `http://localhost:3000` so its session
cookie is available when the provider returns to the app. If you change the origin,
set `EMAIL_OAUTH_ORIGIN` and add the same origin to `CORS_ORIGINS`.

## Gmail

Open **Email Connections** in JobApplier for the setup checklist and copyable callback URL.
After restarting the backend, use **Recheck setup** to make **Connect Gmail** available.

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

## Send application updates and review alerts

Set `SMTP_HOST`, `SMTP_FROM`, and your mail service's port and credentials in the gitignored
root `.env`. Use STARTTLS on port 587 or implicit TLS on port 465 as required by your
mail service. Restart the backend and background worker to load the settings.

On **Reports**, turn on **Daily report** and the application alert option. Select
**Also email them to** to enable delivery to your JobApplier account email. The daily
message lists recent submissions and any drafts waiting for review. Alerts link to the
Applications page. JobApplier uses read-only Gmail consent for incoming messages.


Gmail disconnect attempts to revoke the grant before deleting JobApplier’s tokens.
Existing Outlook mailboxes can still be disconnected. Disconnecting deletes JobApplier’s tokens locally. To remove the Microsoft
consent grant too, remove JobApplier from your Microsoft account or work account’s
app permissions.
