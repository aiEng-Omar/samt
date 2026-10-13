# FINAL_RESULT -- swift_auth

## Phase 1 -- Auth
- `Sources/Auth/Auth.swift` defines `final class Auth`: a user logs in with a password
- `Sources/Auth/Auth.swift` defines `protocol Store`: sessions are kept somewhere
- `Sources/Auth/Auth.swift` defines `extension Auth`: a session is closed

## Phase 2 -- Sessions
- `Sources/Auth/Session.swift` defines `struct Session`: a login opens a session
- `Sources/Auth/Session.swift` defines `enum Role`: a session carries a role
