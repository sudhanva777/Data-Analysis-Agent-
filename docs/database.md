# Database and authentication

See [configuration and diagnostics](../START_HERE.md) and the [technical report](../AUTH_AUDIT.md).

The PostgreSQL users table has a UUID primary key, unique indexed email, bcrypt password hash, display name, active flag and creation/update timestamps. The auth_sessions table has a UUID primary key used as the JWT jti, indexed user_id referencing users.id with cascade on user deletion, and indexed expires_at. No raw JWT or password belongs in either table.

Browser API calls send X-Session-Mode set to cookie. JavaScript receives the profile and an HttpOnly cookie establishes the session. Non-browser clients can omit that header for bearer mode. Send the bearer authorization header on protected calls and logout. Tokens expire after seven days. Sign in again after expiry. There is no refresh token or role hierarchy.
