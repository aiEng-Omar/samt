# PROJECT_STATE -- swift_auth

## Current phase
Phase 2

## Done
- Sources/Auth/Auth.swift -- Auth with login(), Store, logout() in an extension
- Sources/Auth/Session.swift -- Session struct and Role

## Structure notes
A package layout without Package.swift: Sources/Auth. Session was folded into
Auth as a tuple during a refactor and the Done line was never updated.

## Next step
Restore Session.

## Protected rules
Passwords are never logged.
