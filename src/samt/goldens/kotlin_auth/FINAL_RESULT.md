# FINAL_RESULT -- kotlin_auth

## Phase 1 -- Auth
- `src/main/kotlin/app/Auth.kt` defines `class Auth`: a user logs in with a password
- `src/main/kotlin/app/Auth.kt` defines `fun logout`: a session is closed

## Phase 2 -- Sessions
- `src/main/kotlin/app/Auth.kt` defines `data class Session`: a login opens a session
- `src/main/kotlin/app/Auth.kt` defines `fun Session.describe`: a session says who it belongs to
